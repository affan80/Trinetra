// Summary and pass/fail verdict of the measurement runs against the ADR-0002 thresholds (spike #32).
import assert from "node:assert/strict";
import { test } from "node:test";
import { THRESHOLDS, median, summarizeRuns } from "../lib/stats.mjs";

const run = (cold, rss, pan = 20, scroll = 20) => ({ cold_start_ms: cold, idle_rss_mb: rss, pan: { p95: pan, max: pan }, scroll: { p95: scroll, max: scroll } });

test("thresholds are the ADR-0002 numbers", () => {
  assert.deepEqual(THRESHOLDS, { cold_start_ms: 3000, idle_rss_mb: 400, frame_p95_ms: 50 });
});

test("median is the lower middle for an even count, null for none", () => {
  assert.equal(median([3, 1, 2]), 2);
  assert.equal(median([4, 1, 3, 2]), 2);
  assert.equal(median([]), null);
});

test("all runs within limits pass every criterion", () => {
  const s = summarizeRuns([run(1000, 200), run(1200, 210), run(1100, 220)]);
  assert.deepEqual(s.medians, { cold_start_ms: 1100, idle_rss_mb: 210, pan_p95_ms: 20, scroll_p95_ms: 20 });
  assert.deepEqual(s.verdict, { cold_start: "pass", idle_memory: "pass", frames: "pass", overall: "pass" });
  assert.equal(s.errors, 0);
});

test("cold start and memory are judged on the median, so one slow run does not fail", () => {
  const s = summarizeRuns([run(1000, 200), run(9000, 900), run(1100, 210)]);
  assert.equal(s.verdict.cold_start, "pass");
  assert.equal(s.verdict.idle_memory, "pass");
  assert.equal(s.max.cold_start_ms, 9000);
});

test("a median over the limit fails that criterion and the overall verdict", () => {
  const s = summarizeRuns([run(3100, 200), run(3200, 401), run(3001, 402)]);
  assert.deepEqual(s.verdict, { cold_start: "fail", idle_memory: "fail", frames: "pass", overall: "fail" });
});

test("frames fail when any single run has p95 over 50 ms, pan or scroll", () => {
  assert.equal(summarizeRuns([run(1000, 200), run(1000, 200, 20, 51)]).verdict.frames, "fail");
  assert.equal(summarizeRuns([run(1000, 200, 50.1), run(1000, 200)]).verdict.frames, "fail");
  assert.equal(summarizeRuns([run(1000, 200, 50, 50)]).verdict.frames, "pass");
});

test("any errored run makes the result incomplete, never a pass", () => {
  const s = summarizeRuns([run(1000, 200), { error: "timeout" }]);
  assert.equal(s.errors, 1);
  assert.equal(s.verdict.overall, "incomplete");
  assert.equal(s.medians.cold_start_ms, 1000);
});

test("no successful runs gives no medians and an incomplete verdict", () => {
  const s = summarizeRuns([{ error: "timeout" }, { error: "timeout" }]);
  assert.equal(s.medians, null);
  assert.deepEqual(s.verdict, { cold_start: "incomplete", idle_memory: "incomplete", frames: "incomplete", overall: "incomplete" });
});

test("tauri runs also summarize the direct (token already stored) start", () => {
  const s = summarizeRuns([{ ...run(1000, 200), direct_cold_start_ms: 700 }, { ...run(1000, 200), direct_cold_start_ms: 900 }]);
  assert.equal(s.medians.direct_cold_start_ms, 700);
});
