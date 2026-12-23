// Spike #32: the Electron shell serves the export through the same rewrite as the web helper and the Tauri shell.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { isAppUrl, resolve, startPath, assetPath } from "../protocol.mjs";

// The shared table lives in frontend/lib/desktop.test.mjs; read it from there so the copies cannot drift.
const shared = readFileSync(fileURLToPath(new URL("../../../../frontend/lib/desktop.test.mjs", import.meta.url)), "utf8");
const table = /const REWRITE_CASES = (\[[\s\S]*?\n\]);/.exec(shared);
assert.ok(table, "REWRITE_CASES not found in frontend/lib/desktop.test.mjs");
const REWRITE_CASES = new Function(`return ${table[1]}`)();

test("shared table is non-trivial", () => assert.ok(REWRITE_CASES.length >= 20));
for (const [input, expected] of REWRITE_CASES) {
  test(`resolve(${JSON.stringify(input)})`, () => assert.equal(resolve(input), expected));
}

const dist = path.resolve("/tmp/dist-root");
test("assetPath decodes once and stays inside dist", () => {
  assert.equal(assetPath(dist, "/_next/static/chunks/pages/incidents/%5Bid%5D-a.js"), path.join(dist, "_next/static/chunks/pages/incidents/[id]-a.js"));
  assert.equal(assetPath(dist, "/incidents/_/index.html"), path.join(dist, "incidents/_/index.html"));
  assert.equal(assetPath(dist, "/%252e%252e/x"), path.join(dist, "%2e%2e/x"));
  assert.equal(assetPath(dist, "/%zz"), null);
});

test("isAppUrl accepts only the app origin", () => {
  assert.equal(isAppUrl("app://trinetra/"), true);
  assert.equal(isAppUrl("app://trinetra/incidents/abc/?location=x"), true);
  assert.equal(isAppUrl("app://evil/"), false);
  assert.equal(isAppUrl("https://trinetra/"), false);
  assert.equal(isAppUrl("app://trinetra.evil/"), false);
  assert.equal(isAppUrl("not a url"), false);
});

test("startPath keeps safe app paths and falls back to /", () => {
  assert.equal(startPath(undefined), "/");
  assert.equal(startPath("/spike/secrets/?run=a"), "/spike/secrets/?run=a");
  assert.equal(startPath("//evil.example/"), "/");
  assert.equal(startPath("https://evil.example/"), "/");
  assert.equal(startPath("relative"), "/");
  assert.equal(startPath("/a b"), "/");
  assert.equal(startPath("/../x"), "/");
  assert.equal(startPath("/" + "a".repeat(2048)), "/");
});
