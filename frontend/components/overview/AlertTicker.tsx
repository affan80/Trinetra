// SPDX-License-Identifier: AGPL-3.0-only
// Ported from orodruin@a8ae009:frontend/src/NewsTicker.jsx
// The command center's live alert ticker (#102): the most severe recent alerts from GET /api/v1/alerts, refreshed
// every minute. Typed items; a source link is clickable only when it is an absolute http(s) URL (#77).
import { useEffect, useState } from "react";
import { request } from "@/lib/api";
import { alertsPath, toTickerItems, type AlertFeed, type TickerItem } from "@/lib/alertFeed";
import { EXTERNAL_LINK_REL } from "@/lib/safeUrl";

const REFRESH_MS = 60_000;

export function AlertTicker({ token }: { token: string | null }) {
  const [items, setItems] = useState<TickerItem[]>([]);

  useEffect(() => {
    if (!token) return;
    let active = true;
    const load = () => request<AlertFeed>(alertsPath({ hours: 24, limit: 40 }), token)
      .then(feed => { if (active) setItems(toTickerItems(feed.items)); })
      .catch(() => { if (active) setItems([]); });
    void load();
    const timer = window.setInterval(() => void load(), REFRESH_MS);
    return () => { active = false; window.clearInterval(timer); };
  }, [token]);

  if (!token || !items.length) return null;
  return <section className="alert-ticker" aria-label="Live alerts">
    <div className="alert-ticker-label"><span className="heading-dot" />LIVE ALERTS</div>
    <ol className="alert-ticker-track">
      {items.map(item => <li key={item.key} className={`alert-ticker-item severity-${item.severity}`}>
        <span className="alert-ticker-source mono">{item.source}</span>
        {item.href
          ? <a href={item.href} target="_blank" rel={EXTERNAL_LINK_REL}>{item.text}</a>
          : <span>{item.text}</span>}
      </li>)}
    </ol>
  </section>;
}
