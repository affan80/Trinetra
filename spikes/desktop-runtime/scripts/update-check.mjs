// Signed update checks for the Tauri spike (spike #32). Needs the builds from scripts/update-build.mjs.
// Usage: SPIKE_REPORT_PATH=... node scripts/update-check.mjs --mode ok|tampered|interrupt [--installed v001|v001-otherkey] [--out f]
//
// Each launch gets TRINETRA_UPDATE_RUN, so the app checks http://127.0.0.1:8765/latest.json at startup and reports
// {event: "update", phase: "start", version} and then {phase: "result", outcome, ...} with kind "perf".
import { spawn } from "node:child_process";
import { cpSync, existsSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { isMain } from "./lib/entry.mjs";
import { APPS, runApp } from "./lib/run-app.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
export const UPDATE_WORK = process.env.SPIKE_UPDATE_WORK ?? path.resolve(here, "../../../.superpowers/sdd/2026-12-12-desktop-runtime-spike/tmp/update");

// What each mode must show. `launches` lists, per launch, the version the app must start as and the outcome of its
// update attempt ("installed", "rejected-signature", "failed-download", "none").
export const EXPECTATIONS = {
  ok: [{ version: "0.0.1", outcome: "installed" }, { version: "0.0.2", outcome: "none" }],
  tampered: [{ version: "0.0.1", outcome: "rejected-signature" }, { version: "0.0.1", outcome: "rejected-signature" }],
  interrupt: [{ version: "0.0.1", outcome: "failed-download", stillRunning: true }, { version: "0.0.1", outcome: "installed" }, { version: "0.0.2", outcome: "none" }],
};

// The app's failure kind (update.rs failure_kind) decides the outcome, so an install or other failure can never
// pass as the interrupted download that interrupt mode expects (#121 item 6).
const FAILURE_OUTCOMES = { signature: "rejected-signature", download: "failed-download", install: "failed-install" };

/** Maps an update result report to one of the expectation outcomes. */
export function classify(result) {
  if (result.outcome === "installed") return "installed";
  if (result.outcome === "none") return "none";
  return FAILURE_OUTCOMES[result.kind] ?? "failed-other";
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };

async function main() {
  const { values } = parseArgs({ options: { mode: { type: "string" }, installed: { type: "string", default: "v001" }, out: { type: "string" } } });
  const mode = values.mode;
  if (!EXPECTATIONS[mode]) throw new Error("--mode ok|tampered|interrupt");
  const installedCopy = path.join(UPDATE_WORK, values.installed, "Trinetra Spike.app");
  if (!existsSync(installedCopy)) throw new Error(`missing ${installedCopy}; run scripts/update-build.mjs first`);
  // Start every mode from a pristine installed app (an applied update replaces the bundle in place).
  rmSync(APPS.tauri, { recursive: true, force: true });
  cpSync(installedCopy, APPS.tauri, { recursive: true, verbatimSymlinks: true });

  const server = spawn(process.execPath, [path.join(here, "update-server.mjs"), "--mode", mode, "--dir", path.join(UPDATE_WORK, "v002")], { stdio: ["ignore", "inherit", "inherit"] });
  await sleep(500);
  const launches = [];
  try {
    for (const [index, expected] of EXPECTATIONS[mode].entries()) {
      const runId = `update-${mode}-${Date.now()}-${index}`;
      const app = await runApp({ runtime: "tauri", startPath: "/", runId, timeoutMs: 90_000, env: { TRINETRA_UPDATE_RUN: runId } });
      try {
        const start = await app.waitForReport("perf", p => p.event === "update" && p.phase === "start");
        const result = await app.waitForReport("perf", p => p.event === "update" && p.phase === "result");
        await sleep(1500);
        const stillRunning = alive(app.pid);
        const got = { version: start.payload.version, outcome: classify(result.payload), stillRunning, error: result.payload.error ?? null };
        const pass = got.version === expected.version && got.outcome === expected.outcome && (!expected.stillRunning || stillRunning);
        launches.push({ launch: index + 1, expected, got, pass });
      } catch (error) {
        launches.push({ launch: index + 1, expected, got: null, error: String(error), pass: false });
      } finally {
        await app.stop();
      }
    }
  } finally {
    server.kill();
  }
  const summary = { mode, installed: values.installed, at: new Date().toISOString(), pass: launches.every(l => l.pass), launches };
  const text = JSON.stringify(summary, null, 2);
  if (values.out) writeFileSync(values.out, text + "\n");
  console.log(text);
  process.exit(summary.pass ? 0 : 1);
}

if (isMain(import.meta.url, process.argv[1])) await main();
