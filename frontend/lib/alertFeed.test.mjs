// The command center's alert ticker and hotspot list (#102): typed items, links only when http(s) (#77).
import assert from "node:assert/strict";
import test from "node:test";
import { alertsPath, hotspotLabel, toTickerItems } from "./alertFeed.ts";

const ALERT = { id: "gdelt:1", kind: "conflict", severity: 5, title: "Fight: MILITARY → REBELS", place: "Sokoto, Nigeria",
  latitude: 13, longitude: 5, time: "2026-12-23T10:00:00+00:00", source: "GDELT", link: "https://news.example.org/a" };

test("ticker items keep the server's order and carry a label, severity and safe link", () => {
  const items = toTickerItems([ALERT, { ...ALERT, id: "fire:2", kind: "fire", severity: 3, title: "Intense fire — 320 MW", place: null, source: "FIRMS", link: null }]);
  assert.deepEqual(items.map(item => item.key), ["gdelt:1", "fire:2"]);
  assert.deepEqual(items[0], { key: "gdelt:1", source: "GDELT", text: "Fight: MILITARY → REBELS — Sokoto, Nigeria", severity: 5, href: "https://news.example.org/a" });
  assert.equal(items[1].text, "Intense fire — 320 MW");
  assert.equal(items[1].href, null);
});

test("unsafe links never become hrefs", () => {
  for (const link of ["javascript:alert(1)", "data:text/html,x", "//evil.example/x", "/relative", "not a url"]) {
    assert.equal(toTickerItems([{ ...ALERT, link }])[0].href, null, link);
  }
});

test("severity is clamped to 1-5 and malformed items are dropped", () => {
  const items = toTickerItems([{ ...ALERT, severity: 9 }, { ...ALERT, id: "", title: "x" }, { ...ALERT, id: "b", title: "" }, null]);
  assert.deepEqual(items.map(item => [item.key, item.severity]), [["gdelt:1", 5]]);
});

test("alerts path encodes its parameters", () => {
  assert.equal(alertsPath({ hours: 24, limit: 40 }), "alerts?hours=24&limit=40");
  assert.equal(alertsPath({ hours: 24, limit: 40, offset: 40 }), "alerts?hours=24&limit=40&offset=40");
});

test("hotspot label names the place, else the country, else the cell", () => {
  const spot = { latitude: 12, longitude: 6, score: 14.5, events: 3, fires: 1, country: "NG", place: "Sokoto, Nigeria" };
  assert.equal(hotspotLabel(spot), "Sokoto, Nigeria");
  assert.equal(hotspotLabel({ ...spot, place: null }), "NG");
  assert.equal(hotspotLabel({ ...spot, place: null, country: null }), "12.0°, 6.0°");
});
