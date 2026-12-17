// Issue #118: the incident API caps records (newest 200) and reports records_total; the page must say so.
import assert from "node:assert/strict";
import test from "node:test";
import { recordCountLabel } from "./recordCount.ts";

test("all records shown", () => {
  assert.equal(recordCountLabel(12, 12), "12 RECORDS");
  assert.equal(recordCountLabel(1, 1), "1 RECORD");
  assert.equal(recordCountLabel(0, 0), "0 RECORDS");
});

test("capped list says how many exist", () => {
  assert.equal(recordCountLabel(200, 5000), "NEWEST 200 OF 5,000 RECORDS");
});

test("older API without a total falls back to the shown count", () => {
  assert.equal(recordCountLabel(7, undefined), "7 RECORDS");
});
