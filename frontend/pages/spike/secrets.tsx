// Spike #32 secrets check. Visit 1 (no step): sign in with the seed account, store the token, report it.
// Visit 2 (step=verify, after a reload): read the token back and report it; the check script compares the two.
// Visit 3 (step=clear): clear it. Nothing is kept in web storage between visits.
// With &then=<app path>, the verify visit continues to that page (signed in) afterwards.
import { useEffect, useState } from "react";
import { request } from "@/lib/api";
import { rewriteAppPath } from "@/lib/desktop";
import { notInThisBuild, report, runId, spikeEnabled } from "@/lib/spikeReport";
import { tokenStore } from "@/lib/tokenStore";

const SEED_ACCOUNT = { email: "spike-analyst@example.com", password: "spike-password-123" };

export default function SpikeSecrets() {
  const [status, setStatus] = useState("Working…");

  useEffect(() => {
    if (!spikeEnabled) return;
    const run = runId();
    const step = new URLSearchParams(window.location.search).get("step");
    (async () => {
      if (step === "verify") {
        await report("secrets", run, { step, token: await tokenStore.get() });
        setStatus("Verified");
        // Optional hand-off to a measured page in the same session (the Electron baseline keeps no token between launches).
        const then = new URLSearchParams(window.location.search).get("then");
        if (then && then.startsWith("/") && !then.startsWith("//") && !then.includes("://") && rewriteAppPath(then.split(/[?#]/, 1)[0]) !== "/404.html") {
          window.location.replace(then);
        }
      } else if (step === "clear") {
        await tokenStore.clear();
        await report("secrets", run, { step, cleared: (await tokenStore.get()) === null });
        setStatus("Cleared");
      } else {
        const { access_token: token } = await request<{ access_token: string }>("auth/login", undefined, SEED_ACCOUNT);
        await tokenStore.set(token);
        await report("secrets", run, { step: "stored", token });
        const then = new URLSearchParams(window.location.search).get("then");
        window.location.replace(`/spike/secrets/?run=${encodeURIComponent(run)}&step=verify${then ? `&then=${encodeURIComponent(then)}` : ""}`);
      }
    })().catch(error => { setStatus(`Failed: ${String(error)}`); void report("secrets", run, { step, error: String(error) }); });
  }, []);

  if (!spikeEnabled) return <p>{notInThisBuild}</p>;
  return <p role="status">{status}</p>;
}
