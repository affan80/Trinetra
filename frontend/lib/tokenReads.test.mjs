// Pages and components read the session token through lib/tokenStore, never sessionStorage directly: in the Tauri
// build the token lives in the OS keychain, so a direct read finds nothing (#121 item 3).
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

function sources(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return sources(full);
    return /\.(tsx?|jsx?)$/.test(entry.name) ? [full] : [];
  });
}

test("no page or component touches sessionStorage", () => {
  const offenders = ["pages", "components"].flatMap(dir => sources(path.join(frontend, dir)))
    .filter(file => readFileSync(file, "utf8").includes("sessionStorage"))
    .map(file => path.relative(frontend, file));
  assert.deepEqual(offenders, []);
});
