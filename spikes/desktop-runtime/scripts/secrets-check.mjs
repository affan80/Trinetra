// Secrets check for the Tauri spike (spike #32): the session token survives a reload through the keychain, appears
// nowhere else the app writes, and clearing removes the keychain item. The token itself is never written to the results.
// Usage: SPIKE_REPORT_PATH=... node scripts/secrets-check.mjs [--out file.json]
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { KEYCHAIN_SERVICE, resetKeychain, runApp } from "./lib/run-app.mjs";

const ACCOUNT = "http://127.0.0.1:8000";
// Attributes only: reading the secret itself (-w) from the CLI raises a keychain prompt, because the item's ACL names
// the app. Equality is shown instead by the app reading the token back from the keychain after a reload.
const keychainHasItem = () =>
  spawnSync("security", ["find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", ACCOUNT], { stdio: "ignore", timeout: 10_000 }).status === 0;

function* filesUnder(dir) {
  if (!existsSync(dir)) return;
  const stat = statSync(dir);
  if (stat.isFile()) { yield dir; return; }
  for (const entry of readdirSync(dir)) yield* filesUnder(path.join(dir, entry));
}

const lib = path.join(homedir(), "Library");
const tidy = file => file.replace(homedir(), "~").replace(/^\/var\/folders\/[^/]+\/[^/]+\/T\//, "$TMPDIR/");
const SEARCH = [
  path.join(lib, "Application Support/org.trinetra.spike"),
  path.join(lib, "Caches/org.trinetra.spike"),
  path.join(lib, "Caches/trinetra-spike"),
  path.join(lib, "WebKit/org.trinetra.spike"),
  path.join(lib, "WebKit/trinetra-spike"),
  path.join(lib, "HTTPStorages/org.trinetra.spike"),
  path.join(lib, "Saved Application State/org.trinetra.spike.savedState"),
  path.join(lib, "Preferences/org.trinetra.spike.plist"),
];

const checks = [];
const check = (name, pass, detail) => checks.push({ name, pass, detail });

resetKeychain();
const runId = `secrets-${Date.now()}`;
let token = null;
let logs = [];
const first = await runApp({ runtime: "tauri", startPath: `/spike/secrets/?run=${runId}`, runId, timeoutMs: 30_000 });
try {
  const stored = await first.waitForReport("secrets", p => p.step === "stored");
  const verified = await first.waitForReport("secrets", p => p.step === "verify");
  token = stored.payload.token;
  check("token read back after reload equals the stored token", !!token && verified.payload.token === token, "compared in the script");
} catch (error) {
  check("secrets page round trip", false, String(error));
} finally {
  await first.stop();
  logs.push(first.logs.stdout, first.logs.stderr);
}
check("keychain item exists (service trinetra, account = server origin)", !!token && keychainHasItem(), `security find-generic-password -s ${KEYCHAIN_SERVICE} -a ${ACCOUNT} (attributes only)`);

if (token) {
  const needle = Buffer.from(token);
  const searched = [];
  const hits = [];
  for (const location of [...SEARCH, ...logs]) {
    if (!existsSync(location)) continue;
    searched.push(location);
    for (const file of filesUnder(location)) {
      try { if (readFileSync(file).includes(needle)) hits.push(file); } catch { /* unreadable: skip */ }
    }
  }
  check("token absent from app data, caches, WebKit storage, saved state and app output", hits.length === 0, { searched: searched.map(tidy), hits: hits.map(tidy) });
  // Control: the report sink holds the token (the secrets page reports it), so the same search must find it there.
  check("control: the search finds the token where it is known to be (report sink)", readFileSync(process.env.SPIKE_REPORT_PATH).includes(needle), "SPIKE_REPORT_PATH");
}

const clear = await runApp({ runtime: "tauri", startPath: `/spike/secrets/?run=${runId}&step=clear`, runId, timeoutMs: 30_000 });
try {
  const cleared = await clear.waitForReport("secrets", p => p.step === "clear");
  check("page reports the token cleared", cleared.payload.cleared === true, cleared.payload);
} catch (error) {
  check("clear step", false, String(error));
} finally {
  await clear.stop();
}
check("keychain item gone after clear", !keychainHasItem(), "security find-generic-password returns not found");

const summary = { at: new Date().toISOString(), runId, pass: checks.every(c => c.pass), checks };
const { values } = parseArgs({ options: { out: { type: "string" } } });
const text = JSON.stringify(summary, null, 2);
if (values.out) writeFileSync(values.out, text + "\n");
console.log(text);
process.exit(summary.pass ? 0 : 1);
