// Summary and verdict of measurement runs against the ADR-0002 thresholds (spike #32).
// Cold start and idle memory are judged on the median of the runs; frames on every run (p95 <= 50 ms, decided by the
// product owner on 2026-12-12). Any errored run makes the result "incomplete": a partial set is never a pass.
export const THRESHOLDS = { cold_start_ms: 3000, idle_rss_mb: 400, frame_p95_ms: 50 };

export function median(list) {
  const sorted = [...list].sort((a, b) => a - b);
  return sorted.length ? sorted[Math.floor((sorted.length - 1) / 2)] : null;
}

const judge = ok => (ok ? "pass" : "fail");

export function summarizeRuns(runs) {
  const ok = runs.filter(r => !r.error);
  const errors = runs.length - ok.length;
  if (!ok.length) {
    const verdict = { cold_start: "incomplete", idle_memory: "incomplete", frames: "incomplete", overall: "incomplete" };
    return { errors, medians: null, max: null, verdict };
  }
  const pick = key => ok.map(r => r[key]);
  const medians = {
    cold_start_ms: median(pick("cold_start_ms")), idle_rss_mb: median(pick("idle_rss_mb")),
    pan_p95_ms: median(ok.map(r => r.pan.p95)), scroll_p95_ms: median(ok.map(r => r.scroll.p95)),
  };
  if (ok.every(r => r.direct_cold_start_ms != null)) medians.direct_cold_start_ms = median(pick("direct_cold_start_ms"));
  const max = { cold_start_ms: Math.max(...pick("cold_start_ms")), idle_rss_mb: Math.max(...pick("idle_rss_mb")) };
  const verdict = {
    cold_start: judge(medians.cold_start_ms <= THRESHOLDS.cold_start_ms),
    idle_memory: judge(medians.idle_rss_mb <= THRESHOLDS.idle_rss_mb),
    frames: judge(ok.every(r => r.pan.p95 <= THRESHOLDS.frame_p95_ms && r.scroll.p95 <= THRESHOLDS.frame_p95_ms)),
  };
  verdict.overall = errors ? "incomplete" : judge(Object.values(verdict).every(v => v === "pass"));
  return { errors, medians, max, verdict };
}
