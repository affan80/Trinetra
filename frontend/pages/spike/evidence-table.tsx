// Spike #32: the existing evidence table with 1,000 records (10 pages of 100), for the scroll-smoothness measurement.
import { useEffect, useRef, useState } from "react";
import { RecentEvidenceTable } from "@/components/evidence/RecentEvidenceTable";
import { request } from "@/lib/api";
import { measureFrames, measureMode, notInThisBuild, report, runId, scrollThrough, spikeEnabled } from "@/lib/spikeReport";
import { tokenStore } from "@/lib/tokenStore";
import type { EvidenceRecord } from "@/types/overview";

const PAGES = 10;
const PAGE_SIZE = 100;

export default function SpikeEvidenceTable() {
  const [records, setRecords] = useState<EvidenceRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!spikeEnabled) return;
    let active = true;
    (async () => {
      const token = await tokenStore.get();
      if (!token) throw new Error("Sign in first");
      const pages = await Promise.all(Array.from({ length: PAGES }, (_, page) =>
        request<EvidenceRecord[]>(`spike/evidence-records?limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}`, token)));
      if (active) setRecords(pages.flat());
    })().catch(cause => { if (active) setError(cause instanceof Error ? cause.message : "Load failed"); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!records.length) return;
    void report("perf", runId(), { event: "interactive", page: "evidence-table", rows: records.length, t_ms: Date.now() }).then(() => {
      const scroller = containerRef.current?.querySelector<HTMLElement>(".panel-scroll");
      if (measureMode() === "scroll" && scroller) return measureFrames("scroll", () => scrollThrough(scroller, 10_000));
    });
  }, [records]);

  if (!spikeEnabled) return <p>{notInThisBuild}</p>;
  if (error) return <p role="alert">{error}</p>;
  return <div ref={containerRef} className="spike-evidence-table" style={{ height: "100vh", display: "flex", flexDirection: "column" }}>
    <p className="mono">{records.length} records</p>
    <RecentEvidenceTable records={records} rawOutputs={[]} selectedId={selectedId} onSelect={setSelectedId} />
  </div>;
}
