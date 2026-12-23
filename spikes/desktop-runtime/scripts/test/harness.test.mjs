// Regressions for the spike harness review findings (#121 items 5-7).
import assert from "node:assert/strict";
import { appendFileSync, mkdirSync, mkdtempSync, realpathSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import { isMain } from "../lib/entry.mjs";
import { readReports } from "../lib/run-app.mjs";
import { classify } from "../update-check.mjs";

function scratch(name) {
  return mkdtempSync(path.join(tmpdir(), name));
}

test("isMain matches a script path with spaces and non-ASCII characters", () => {
  const dir = path.join(scratch("spike entry "), "dossier é");
  mkdirSync(dir);
  const script = path.join(dir, "check.mjs");
  writeFileSync(script, "");
  assert.equal(isMain(pathToFileURL(realpathSync(script)).href, script), true);
});

test("isMain follows a symlinked script path", () => {
  const dir = scratch("spike-entry-");
  const script = path.join(dir, "check.mjs");
  writeFileSync(script, "");
  const link = path.join(dir, "link.mjs");
  symlinkSync(script, link);
  assert.equal(isMain(pathToFileURL(realpathSync(script)).href, link), true);
});

test("isMain is false for another script and for no script", () => {
  const dir = scratch("spike-entry-");
  const script = path.join(dir, "check.mjs");
  const other = path.join(dir, "other.mjs");
  writeFileSync(script, ""); writeFileSync(other, "");
  assert.equal(isMain(pathToFileURL(realpathSync(script)).href, other), false);
  assert.equal(isMain(pathToFileURL(realpathSync(script)).href, undefined), false);
});

test("classify uses the reported failure kind, not only the message", () => {
  assert.equal(classify({ outcome: "error", kind: "install", error: "permission denied" }), "failed-install");
  assert.equal(classify({ outcome: "error", kind: "other", error: "unexpected" }), "failed-other");
  assert.equal(classify({ outcome: "error", kind: "download", error: "connection reset" }), "failed-download");
  assert.equal(classify({ outcome: "error", kind: "signature", error: "signature: bad" }), "rejected-signature");
  assert.equal(classify({ outcome: "installed" }), "installed");
  assert.equal(classify({ outcome: "none" }), "none");
});

test("readReports ignores a half-written last line and unparseable lines", () => {
  const file = path.join(scratch("spike-reports-"), "r.jsonl");
  writeFileSync(file, '{"kind":"perf","run_id":"a","payload":{}}\nnot json\n');
  appendFileSync(file, '{"kind":"probe","run_id":"a","payload":{}}\n{"kind":"perf","run_id":"a","pay');
  const saved = process.env.SPIKE_REPORT_PATH;
  process.env.SPIKE_REPORT_PATH = file;
  try {
    assert.deepEqual(readReports().map(record => record.kind), ["perf", "probe"]);
  } finally {
    if (saved === undefined) delete process.env.SPIKE_REPORT_PATH; else process.env.SPIKE_REPORT_PATH = saved;
  }
});
