// Spike #32 measurement plumbing: pages report to the spike-only backend sink (POST /api/v1/spike/report),
// so measuring needs no extra IPC command. Active only in the desktop export or with NEXT_PUBLIC_SPIKE=1.
import { apiUrl, isDesktop } from "./desktop";
import { frameStats, recordFrames } from "./frameStats";

export const spikeEnabled: boolean = isDesktop || process.env.NEXT_PUBLIC_SPIKE === "1";

export type ReportKind = "perf" | "probe" | "secrets";

function param(name: string): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get(name);
}

export const runId = (): string => param("run") ?? "";
export const measureMode = (): string | null => param("measure");

export async function report(kind: ReportKind, run: string, payload: Record<string, unknown>): Promise<void> {
  if (!spikeEnabled) return;
  try {
    await fetch(apiUrl("spike/report"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, run_id: run, payload }),
    });
  } catch {
    // The measurement scripts treat a missing report as a failed run.
  }
}

const sleep = (ms: number) => new Promise(resolve => window.setTimeout(resolve, ms));

/** Records frame intervals while `drive` runs, then reports them as `{event: "frames", scenario, stats, intervals}`. */
export async function measureFrames(scenario: string, drive: () => Promise<void>): Promise<void> {
  const recorder = recordFrames();
  await drive();
  const intervals = recorder.stop();
  await report("perf", runId(), { event: "frames", scenario, stats: frameStats(intervals), intervals });
}

/** Fixed 10 s pan/zoom script over the overview map (exposed by LeafletMap in spike builds). */
export async function runPanScript(): Promise<void> {
  const map = (window as unknown as { __trinetraSpikeMap?: import("leaflet").Map }).__trinetraSpikeMap;
  if (!map) return;
  const steps: [number, number][] = [[300, 0], [0, 300], [-300, 0], [0, -300]];
  for (let i = 0; i < 20; i++) {
    map.panBy(steps[i % 4], { animate: true, duration: 0.4 });
    if (i % 5 === 4) map.setZoom(map.getZoom() + (i % 10 === 4 ? 1 : -1));
    await sleep(500);
  }
}

/** Scrolls an element from top to bottom over `durationMs`, one step per frame. */
export function scrollThrough(element: HTMLElement, durationMs: number): Promise<void> {
  return new Promise(resolve => {
    const start = performance.now();
    const distance = element.scrollHeight - element.clientHeight;
    const step = (now: number) => {
      const progress = Math.min(1, (now - start) / durationMs);
      element.scrollTop = distance * progress;
      if (progress < 1) requestAnimationFrame(step);
      else resolve();
    };
    requestAnimationFrame(step);
  });
}

export const notInThisBuild = "This page exists only in spike builds.";
