import { test } from "node:test";
import assert from "node:assert/strict";
import { frameStats } from "./frameStats.ts";

test("counts frames, max and frames over 50 ms", () => {
  const stats = frameStats([16, 16, 16, 60]);
  assert.equal(stats.count, 4);
  assert.equal(stats.max, 60);
  assert.equal(stats.over50, 1);
});

test("p95 uses the nearest-rank method", () => {
  const intervals = Array.from({ length: 100 }, (_, i) => i + 1);
  assert.equal(frameStats(intervals).p95, 95);
  // order does not matter
  assert.equal(frameStats([...intervals].reverse()).p95, 95);
});

test("exactly 50 ms is not over the threshold", () => {
  assert.equal(frameStats([50, 50.0001]).over50, 1);
});

test("an empty run is all zeros", () => {
  assert.deepEqual(frameStats([]), { count: 0, p95: 0, max: 0, over50: 0 });
});
