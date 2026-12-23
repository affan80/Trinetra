// Spike #32 measurements: cold start to an interactive overview, idle memory, frame times, bundle size.
// Usage: SPIKE_REPORT_PATH=... node scripts/measure.mjs --runtime tauri|electron [--runs 10] [--idle-s 60] [--out f]
//
// Both runtimes are timed on the same page sequence, because the Electron baseline keeps no token between launches:
// launch at /spike/secrets/ (sign in, store, reload, read back) which hands off to the overview. cold_start_ms is
// launch -> overview "interactive" (data loaded and the first map tiles drawn). Tauri also gets direct_cold_start_ms:
// launch straight at the overview with the token already in the keychain (the product path).
import { spawnSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { APPS, resetKeychain, runApp } from "./lib/run-app.mjs";
import { THRESHOLDS, summarizeRuns } from "./lib/stats.mjs";
import { otherWebKitApps, tauriRss, treeRss, webKitPids } from "./memory.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const INTERACTIVE_TIMEOUT_MS = 15_000;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const enc = encodeURIComponent;
const summary = frames => frames && { p95: +frames.p95.toFixed(1), max: +frames.max.toFixed(1), count: frames.count, over50: frames.over50 };

const { values } = parseArgs({ options: {
  runtime: { type: "string" }, runs: { type: "string", default: "10" }, "idle-s": { type: "string", default: "60" }, out: { type: "string" },
} });
const runtime = values.runtime;
if (!APPS[runtime]) throw new Error("--runtime tauri|electron");
const runs = Number(values.runs);
const idleMs = Number(values["idle-s"]) * 1000;

/** One launch; resolves with the interactive report or throws "timeout". */
async function launch(startPath, runId, page) {
  const webKitBefore = runtime === "tauri" ? webKitPids() : null;
  const app = await runApp({ runtime, startPath, runId, timeoutMs: INTERACTIVE_TIMEOUT_MS + 10_000 });
  try {
    const interactive = await app.waitForReport("perf", p => p.event === "interactive" && p.page === page, Math.max(0, app.launchedAtMs + INTERACTIVE_TIMEOUT_MS - Date.now()))
      .catch(() => { throw new Error("timeout"); });
    return { app, interactive, webKitBefore };
  } catch (error) {
    await app.stop();
    throw error;
  }
}

async function oneRun(index) {
  const run = { run: index + 1 };
  const base = `m-${runtime}-${Date.now()}-${index}`;
  try {
    if (runtime === "tauri") resetKeychain();
    // 1. Cold start (same sequence both runtimes) + pan frames + idle memory.
    const panId = `${base}-pan`;
    const { app, interactive, webKitBefore } = await launch(`/spike/secrets/?run=${panId}&then=${enc(`/?run=${panId}&measure=pan`)}`, panId, "overview");
    try {
      run.cold_start_ms = interactive.payload.t_ms - app.launchedAtMs;
      if (run.cold_start_ms > INTERACTIVE_TIMEOUT_MS) throw new Error("timeout");
      const pan = await app.waitForReport("perf", p => p.event === "frames" && p.scenario === "pan", 30_000);
      run.pan = summary(pan.payload.stats);
      await sleep(Math.max(0, interactive.received_at_ms + idleMs - Date.now()));
      const memory = runtime === "tauri" ? tauriRss(app.pid, webKitBefore) : treeRss(app.pid);
      run.idle_rss_mb = +memory.rssMb.toFixed(1);
      run.processes = memory.processes;
    } finally {
      await app.stop();
    }
    // 2. Scroll frames over the 1,000-row table.
    const scrollId = `${base}-scroll`;
    const scroll = await launch(`/spike/secrets/?run=${scrollId}&then=${enc(`/spike/evidence-table/?run=${scrollId}&measure=scroll`)}`, scrollId, "evidence-table");
    try {
      const frames = await scroll.app.waitForReport("perf", p => p.event === "frames" && p.scenario === "scroll", 30_000);
      run.scroll = summary(frames.payload.stats);
    } finally {
      await scroll.app.stop();
    }
    // 3. Tauri only: direct start at the overview with the token already in the keychain.
    if (runtime === "tauri") {
      const directId = `${base}-direct`;
      const direct = await launch(`/?run=${directId}`, directId, "overview");
      run.direct_cold_start_ms = direct.interactive.payload.t_ms - direct.app.launchedAtMs;
      await direct.app.stop();
    }
  } catch (error) {
    for (const key of ["cold_start_ms", "pan", "idle_rss_mb", "processes", "scroll", "direct_cold_start_ms"]) delete run[key];
    run.error = error.message === "timeout" ? "timeout" : String(error.message ?? error);
  }
  console.error(`${runtime} run ${index + 1}: ${run.error ?? `cold ${run.cold_start_ms} ms, rss ${run.idle_rss_mb} MB, pan p95 ${run.pan?.p95}, scroll p95 ${run.scroll?.p95}`}`);
  await sleep(2000);
  return run;
}

const bundleBytes = Number(spawnSync("du", ["-sk", APPS[runtime]], { encoding: "utf8" }).stdout.split(/\s/)[0]) * 1024;
const environment = {
  at: new Date().toISOString(),
  hardware: spawnSync("sysctl", ["-n", "machdep.cpu.brand_string"], { encoding: "utf8" }).stdout.trim(),
  memory_gb: Number(spawnSync("sysctl", ["-n", "hw.memsize"], { encoding: "utf8" }).stdout) / 2 ** 30,
  macos: spawnSync("sw_vers", ["-productVersion"], { encoding: "utf8" }).stdout.trim(),
  other_webkit_apps_running: otherWebKitApps(),
  disk_cache: "warm (no cold boot)",
};
const results = [];
for (let i = 0; i < runs; i++) results.push(await oneRun(i));
const out = { runtime, environment, thresholds: THRESHOLDS, bundle_bytes: bundleBytes, runs: results, ...summarizeRuns(results) };
const file = values.out ?? path.resolve(here, `../measure/results/${runtime}.json`);
writeFileSync(file, JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({ file: path.relative(process.cwd(), file), errors: out.errors, medians: out.medians, verdict: out.verdict }, null, 2));
process.exit(out.errors === 0 ? 0 : 1);
