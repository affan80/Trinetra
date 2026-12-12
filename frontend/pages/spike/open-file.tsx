// Spike #32: the native file dialog through the open_evidence_file bridge command.
import { useState } from "react";
import { notInThisBuild, report, runId, spikeEnabled } from "@/lib/spikeReport";
import { tauriInvoke } from "@/lib/tokenStore";

interface FileSummary { name: string; size: number; sha256: string; content_type: string }

export default function SpikeOpenFile() {
  const [summary, setSummary] = useState<FileSummary | null>(null);
  const [status, setStatus] = useState("");

  async function openFile() {
    const invoke = tauriInvoke();
    if (!invoke) { setStatus("The native file dialog is only available in the Tauri build."); return; }
    try {
      const result = (await invoke("open_evidence_file")) as FileSummary | null;
      setSummary(result);
      setStatus(result ? "" : "Cancelled");
      void report("perf", runId(), { event: "open-file", summary: result });
    } catch (error) {
      setSummary(null);
      setStatus(`Refused: ${String(error)}`);
    }
  }

  if (!spikeEnabled) return <p>{notInThisBuild}</p>;
  return <main style={{ padding: 32 }}>
    <button type="button" onClick={() => void openFile()}>Open file</button>
    {status && <p role="status">{status}</p>}
    {summary && <dl className="mono">
      <dt>Name</dt><dd>{summary.name}</dd>
      <dt>Size</dt><dd>{summary.size} bytes</dd>
      <dt>SHA-256</dt><dd>{summary.sha256}</dd>
      <dt>Type</dt><dd>{summary.content_type}</dd>
    </dl>}
  </main>;
}
