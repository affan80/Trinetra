// The command center's alert feed and hotspots (#102), as served by GET /api/v1/alerts and /api/v1/hotspots.
// Everything here is display logic, kept out of the components so it is tested (`npm test`).
import { safeExternalUrl } from "./safeUrl.ts";

export type AlertKind = "conflict" | "disaster" | "fire";

export type AlertItem = {
  id: string;
  kind: AlertKind;
  severity: number;
  title: string;
  place: string | null;
  latitude: number | null;
  longitude: number | null;
  time: string | null;
  source: string;
  link: string | null;
};

export type AlertFeed = { items: AlertItem[]; next_offset: number | null };

export type Hotspot = {
  latitude: number;
  longitude: number;
  score: number;
  events: number;
  fires: number;
  country: string | null;
  place: string | null;
};

export type Hotspots = { formula: string; window_hours: number; cell_degrees: number; hotspots: Hotspot[] };

export type TickerItem = { key: string; source: string; text: string; severity: number; href: string | null };

export function alertsPath(params: { hours: number; limit: number; offset?: number }): string {
  const query = new URLSearchParams({ hours: String(params.hours), limit: String(params.limit) });
  if (params.offset) query.set("offset", String(params.offset));
  return `alerts?${query.toString()}`;
}

// Server order is kept (most severe, newest first). A link becomes an href only if it is an absolute http(s) URL (#77).
export function toTickerItems(alerts: ReadonlyArray<AlertItem | null | undefined>): TickerItem[] {
  const items: TickerItem[] = [];
  for (const alert of alerts) {
    if (!alert || !alert.id || !alert.title) continue;
    items.push({
      key: alert.id,
      source: alert.source,
      text: alert.place ? `${alert.title} — ${alert.place}` : alert.title,
      severity: Math.min(5, Math.max(1, Math.round(alert.severity) || 1)),
      href: safeExternalUrl(alert.link),
    });
  }
  return items;
}

export function hotspotLabel(spot: Hotspot): string {
  return spot.place || spot.country || `${spot.latitude.toFixed(1)}°, ${spot.longitude.toFixed(1)}°`;
}
