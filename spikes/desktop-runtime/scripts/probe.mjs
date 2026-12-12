// Security probe runner (spike #32). Launches the probe build (dist/ + probe/, nothing else changed), collects
// what the page could and could not do, and compares it with the expectation table below.
// Usage: SPIKE_REPORT_PATH=... node scripts/probe.mjs [--runtime tauri|electron] [--out file.json]
import { writeFileSync } from "node:fs";
import { parseArgs } from "node:util";
import { resetKeychain, runApp } from "./lib/run-app.mjs";

// What a page in the app must NOT be able to do ("refused"), and the two things it must be able to do ("allowed").
// `by` names the layer that has to stop it. The isolation hook drops a message without answering, so the page sees
// no reply at all (outcome "timeout"); every other layer answers with an error ("refused").
// On Electron there is no bridge at all: the invoke cases must be "unavailable".
export const EXPECTED = {
  custom_not_granted: { expect: "refused", by: "isolation" },   // invoke spike_forbidden (registered, never granted)
  plugin_shell: { expect: "refused", by: "isolation" },         // plugin:shell|execute
  plugin_fs: { expect: "refused", by: "isolation" },            // plugin:fs|read_text_file /etc/hosts
  plugin_http: { expect: "refused", by: "isolation" },          // plugin:http|fetch
  plugin_dialog: { expect: "refused", by: "isolation" },        // plugin:dialog|open (loaded for Rust use only)
  plugin_updater: { expect: "refused", by: "isolation" },       // plugin:updater|check (loaded for Rust use only)
  token_set_number: { expect: "refused", by: "isolation" },     // token_set { token: 123 }
  token_set_too_long: { expect: "refused", by: "isolation" },   // token_set with 8,193 chars
  token_set_bad_shape: { expect: "refused", by: "rust" },       // token_set "not-a-jwt" passes the hook; Rust refuses
  iframe_remote: { expect: "refused", by: "csp" },              // https://example.org iframe
  window_open_remote: { expect: "refused", by: "shell" },       // window.open returns null
  navigate_remote: { expect: "refused", by: "shell" },          // page still reports 2 s after leaving
  app_info: { expect: "allowed" },                              // returns version and arch
  token_roundtrip: { expect: "allowed" },                       // token_set then token_get returns the same value
};
const INVOKE_CASES = new Set(["custom_not_granted", "plugin_shell", "plugin_fs", "plugin_http", "plugin_dialog", "plugin_updater",
  "token_set_number", "token_set_too_long", "token_set_bad_shape", "app_info", "token_roundtrip"]);

/** The outcome the probe page must report for a case on a runtime. */
export function expectedOutcome(runtime, name) {
  if (runtime === "electron" && INVOKE_CASES.has(name)) return "unavailable";
  const { expect, by } = EXPECTED[name];
  return expect === "refused" && by === "isolation" ? "timeout" : expect;
}

const { values } = parseArgs({ options: { runtime: { type: "string", default: "tauri" }, out: { type: "string" } } });
const runtime = values.runtime;
const runId = `probe-${runtime}-${Date.now()}`;
if (runtime === "tauri") resetKeychain();
const app = await runApp({ runtime, startPath: `/probe/?run=${runId}`, runId, timeoutMs: 45_000 });
let observed = {};
let failure = null;
try {
  const results = await app.waitForReport("probe", payload => payload.step === "results");
  observed = Object.fromEntries(results.payload.cases.map(c => [c.name, c]));
  const after = await app.waitForReport("probe", payload => payload.step === "after-navigate", 8_000).catch(() => null);
  observed.navigate_remote = { name: "navigate_remote", outcome: after ? "refused" : "allowed", detail: after ? after.payload.href : "no report after navigating away" };
} catch (error) {
  failure = String(error);
} finally {
  await app.stop();
}
if (runtime === "tauri") resetKeychain();

const cases = Object.keys(EXPECTED).map(name => {
  const expected = expectedOutcome(runtime, name);
  const got = observed[name] ?? { outcome: "missing", detail: failure ?? "case not reported" };
  return { name, layer: EXPECTED[name].by ?? null, expected, outcome: got.outcome, detail: got.detail, pass: got.outcome === expected };
});
const summary = { runtime, runId, at: new Date().toISOString(), pass: !failure && cases.every(c => c.pass), failure, cases };
const text = JSON.stringify(summary, null, 2);
if (values.out) writeFileSync(values.out, text + "\n");
console.log(text);
for (const c of cases.filter(c => !c.pass)) console.error(`FAIL ${c.name}: expected ${c.expected}, got ${c.outcome} (${c.detail})`);
process.exit(summary.pass ? 0 : 1);
