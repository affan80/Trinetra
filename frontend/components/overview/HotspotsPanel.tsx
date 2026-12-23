// Threat hotspots (#102) from GET /api/v1/hotspots: scored grid cells of recent GDELT events, reinforced by fires.
// The scoring formula (hotspots-v1) is documented in backend/app/services/hotspots.py.
import { useEffect, useState } from "react";
import { request } from "@/lib/api";
import { hotspotLabel, type Hotspots } from "@/lib/alertFeed";

const REFRESH_MS = 5 * 60_000;

export function HotspotsPanel({ token }: { token: string | null }) {
  const [data, setData] = useState<Hotspots | null>(null);

  useEffect(() => {
    if (!token) return;
    let active = true;
    const load = () => request<Hotspots>("hotspots?window_hours=48&limit=8", token)
      .then(body => { if (active) setData(body); })
      .catch(() => { if (active) setData(null); });
    void load();
    const timer = window.setInterval(() => void load(), REFRESH_MS);
    return () => { active = false; window.clearInterval(timer); };
  }, [token]);

  return <section className="panel hotspots-panel" aria-label="Threat hotspots">
    <div className="panel-header"><div><span className="panel-kicker">HOTSPOTS / 48 HOURS</span><h2>Threat hotspots</h2></div></div>
    <ol className="panel-scroll hotspot-list">
      {data?.hotspots.length ? data.hotspots.map(spot => <li key={`${spot.latitude},${spot.longitude}`} className="hotspot-row">
        <span className="hotspot-score mono">{spot.score.toFixed(1)}</span>
        <span className="hotspot-place">{hotspotLabel(spot)}</span>
        <span className="hotspot-counts mono">{spot.events} events{spot.fires ? ` · ${spot.fires} fires` : ""}</span>
      </li>) : <li className="hotspot-empty">{data ? "No hotspots in the last 48 hours" : "Awaiting API"}</li>}
    </ol>
  </section>;
}
