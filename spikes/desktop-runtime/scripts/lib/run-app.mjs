// Launches a packaged spike app and follows the report sink (spike #32). Used by the probe, secrets, update and
// measurement scripts. Launches through `open -n` so the window is activated like a user launch (a bare exec from
// a terminal lands in a Stage Manager strip, where WebKit throttles rendering); stdout/stderr go to files.
import { spawnSync } from "node:child_process";
import { closeSync, existsSync, mkdtempSync, openSync, readFileSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
export const APPS = {
  tauri: path.join(root, "tauri/src-tauri/target/release/bundle/macos/Trinetra Spike.app"),
  electron: path.join(root, "electron/build/out/Trinetra Spike Electron-darwin-arm64/Trinetra Spike Electron.app"),
};
const BINARIES = { tauri: "Contents/MacOS/trinetra-spike", electron: "Contents/MacOS/Trinetra Spike Electron" };
export const KEYCHAIN_SERVICE = "trinetra";

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

export function reportPath() {
  const file = process.env.SPIKE_REPORT_PATH;
  if (!file) throw new Error("SPIKE_REPORT_PATH is not set (the backend writes reports there)");
  return file;
}

/** Reads the report records appended after `offset`. Only newline-terminated lines count, because the backend may be
 * mid-write on the last one, and a line that is not JSON is skipped rather than failing the run (#121 item 7). */
export function readReports(offset = 0) {
  const file = reportPath();
  if (!existsSync(file)) return [];
  const text = readFileSync(file).subarray(offset).toString("utf8");
  return text.slice(0, text.lastIndexOf("\n") + 1).split("\n").filter(Boolean).flatMap(line => {
    try { return [JSON.parse(line)]; } catch { return []; }
  });
}

/** Removes every keychain item of the spike service. A rebuilt unsigned app cannot read an item the previous build made
 * (the ACL names the old ad-hoc signature) and would wait on a keychain prompt. */
export function resetKeychain() {
  for (let i = 0; i < 10; i++) {
    if (spawnSync("security", ["delete-generic-password", "-s", KEYCHAIN_SERVICE], { stdio: "ignore" }).status !== 0) return;
  }
}

function pidOf(binary) {
  const found = spawnSync("pgrep", ["-n", "-f", binary], { encoding: "utf8" });
  const pid = Number.parseInt(found.stdout.trim(), 10);
  return Number.isFinite(pid) ? pid : null;
}

const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };

export async function runApp({ runtime, startPath, runId, timeoutMs = 60_000, env = {} }) {
  const app = APPS[runtime];
  if (!app || !existsSync(app)) throw new Error(`no packaged ${runtime} app at ${app}`);
  const binary = path.join(app, BINARIES[runtime]);
  const before = pidOf(binary);
  if (before) throw new Error(`${runtime} app already running (pid ${before})`);
  const logs = mkdtempSync(path.join(tmpdir(), `spike-${runtime}-`));
  const stdout = path.join(logs, "stdout.log");
  const stderr = path.join(logs, "stderr.log");
  for (const file of [stdout, stderr]) closeSync(openSync(file, "w"));
  const offset = existsSync(reportPath()) ? statSync(reportPath()).size : 0;
  const envArgs = Object.entries({ ...env, TRINETRA_START_PATH: startPath }).flatMap(([key, value]) => ["--env", `${key}=${value}`]);
  const launchedAtMs = Date.now();
  const opened = spawnSync("open", ["-n", "--stdout", stdout, "--stderr", stderr, ...envArgs, app], { encoding: "utf8" });
  if (opened.status !== 0) throw new Error(`open failed: ${opened.stderr}`);
  let pid = null;
  for (let i = 0; i < 50 && !pid; i++) { await sleep(100); pid = pidOf(binary); }
  if (!pid) throw new Error(`${runtime} app did not start`);

  async function waitForReport(kind, predicate = () => true, waitMs = timeoutMs) {
    const deadline = Date.now() + waitMs;
    while (Date.now() < deadline) {
      const match = readReports(offset).find(record => record.kind === kind && record.run_id === runId && predicate(record.payload, record));
      if (match) return match;
      await sleep(200);
    }
    throw new Error(`timed out after ${waitMs} ms waiting for a ${kind} report (run ${runId})`);
  }

  async function stop() {
    if (alive(pid)) process.kill(pid, "SIGTERM");
    for (let i = 0; i < 50 && alive(pid); i++) await sleep(100);
    if (alive(pid)) process.kill(pid, "SIGKILL");
  }

  return { pid, launchedAtMs, logs: { stdout, stderr }, reports: () => readReports(offset).filter(r => r.run_id === runId), waitForReport, stop };
}
