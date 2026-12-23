/** Frame-interval statistics for the spike's smoothness measurement (#32). Pass/fail is p95 ≤ 50 ms. */
export interface FrameStats { count: number; p95: number; max: number; over50: number }

export function frameStats(intervalsMs: number[]): FrameStats {
  if (!intervalsMs.length) return { count: 0, p95: 0, max: 0, over50: 0 };
  const sorted = [...intervalsMs].sort((a, b) => a - b);
  const rank = Math.ceil(0.95 * sorted.length); // nearest-rank: 1-based
  return {
    count: sorted.length,
    p95: sorted[rank - 1],
    max: sorted[sorted.length - 1],
    over50: sorted.filter(interval => interval > 50).length,
  };
}

/** Records requestAnimationFrame intervals until `stop()` is called. */
export function recordFrames(): { stop: () => number[] } {
  const intervals: number[] = [];
  let last = performance.now();
  let running = true;
  const tick = (now: number) => {
    if (!running) return;
    intervals.push(now - last);
    last = now;
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  return { stop: () => { running = false; return intervals; } };
}
