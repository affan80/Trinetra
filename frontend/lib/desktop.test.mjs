// Tests for the desktop (static export) helpers. Spike #32.
// rewriteAppPath cases are shared with the Tauri and Electron shells.
import assert from "node:assert/strict";
import test from "node:test";
import { apiUrl, incidentIdFromLocation, rewriteAppPath, tileUrl } from "./desktop.ts";

function withEnv(env, fn) {
  const saved = {};
  for (const key of Object.keys(env)) { saved[key] = process.env[key]; if (env[key] === undefined) delete process.env[key]; else process.env[key] = env[key]; }
  try { return fn(); } finally { for (const key of Object.keys(saved)) { if (saved[key] === undefined) delete process.env[key]; else process.env[key] = saved[key]; } }
}
const desktop = { NEXT_PUBLIC_DESKTOP: "1", NEXT_PUBLIC_SERVER_ORIGIN: "http://127.0.0.1:8000" };
const web = { NEXT_PUBLIC_DESKTOP: undefined, NEXT_PUBLIC_SERVER_ORIGIN: undefined };

test("apiUrl uses the proxy on web", () => {
  withEnv(web, () => assert.equal(apiUrl("overview"), "/api/backend/overview"));
});

test("apiUrl targets the server origin on desktop", () => {
  withEnv(desktop, () => assert.equal(apiUrl("overview"), "http://127.0.0.1:8000/api/v1/overview"));
});

test("tileUrl keeps the proxy on web", () => {
  withEnv(web, () => {
    assert.equal(tileUrl("dark"), "/api/map-tile/dark/{z}/{x}/{y}.png");
    assert.equal(tileUrl("street"), "/api/map-tile/street/{z}/{x}/{y}.png");
    assert.equal(tileUrl("satellite"), "/api/map-tile/satellite/{z}/{x}/{y}.jpg");
  });
});

test("tileUrl goes direct to upstream hosts on desktop", () => {
  withEnv(desktop, () => {
    assert.ok(tileUrl("satellite").startsWith("https://server.arcgisonline.com/"));
    assert.equal(tileUrl("dark"), "https://a.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png");
    assert.equal(tileUrl("street"), "https://a.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png");
  });
});

// SHARED CASE TABLE: Tasks 3 (Tauri) and 5 (Electron) must copy these cases verbatim.
// Any input with a ".." segment (raw or percent-decoded), a backslash, a NUL, or bad percent-encoding maps to /404.html.
const REWRITE_CASES = [
  ["/incidents/3f1c9a52-7b1e-4c0d-9a55-0e1f2a3b4c5d", "/incidents/_/index.html"],
  ["/incidents/abc/", "/incidents/_/index.html"],
  ["/", "/index.html"],
  ["/collection", "/collection/index.html"],
  ["/_next/static/x.js", "/_next/static/x.js"],
  ["/incidents/../etc", "/404.html"],
  ["/a/../../etc", "/404.html"],
  ["/../x", "/404.html"],
  ["/_next/../../x.js", "/404.html"],
  ["/../../etc/passwd.txt", "/404.html"],
  ["/%2e%2e/x", "/404.html"],
  ["/%2E%2E/x", "/404.html"],
  ["/.%2e/x", "/404.html"],
  ["/incidents/%2e%2e/etc", "/404.html"],
  ["/a\\b", "/404.html"],
  ["/a%5Cb", "/404.html"],
  ["/a%00b", "/404.html"],
  ["/a\u0000b", "/404.html"],
  ["/%zz", "/404.html"],
  ["/a..b", "/a..b"],
];
for (const [input, expected] of REWRITE_CASES) {
  test(`rewriteAppPath(${input})`, () => assert.equal(rewriteAppPath(input), expected));
}

test("incidentIdFromLocation", () => {
  assert.equal(incidentIdFromLocation("/incidents/abc"), "abc");
  assert.equal(incidentIdFromLocation("/incidents/abc/"), "abc");
  assert.equal(incidentIdFromLocation("/collection"), null);
});
