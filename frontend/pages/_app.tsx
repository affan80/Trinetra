import "@/styles/globals.css";
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import type { AppProps } from "next/app";
import { report, runId, spikeEnabled } from "@/lib/spikeReport";

export default function App({ Component, pageProps }: AppProps) {
  // Spike #32: page errors reach the report sink, since release desktop builds have no devtools.
  useEffect(() => {
    if (!spikeEnabled) return;
    const onError = (event: ErrorEvent) => void report("perf", runId(), { event: "page-error", message: String(event.message), href: window.location.href });
    const onRejection = (event: PromiseRejectionEvent) => void report("perf", runId(), { event: "page-error", message: String(event.reason), href: window.location.href });
    window.addEventListener("error", onError);
    window.addEventListener("unhandledrejection", onRejection);
    return () => { window.removeEventListener("error", onError); window.removeEventListener("unhandledrejection", onRejection); };
  }, []);
  return <Component {...pageProps} />;
}
