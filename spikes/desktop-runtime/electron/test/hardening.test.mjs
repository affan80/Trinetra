// Spike #32: the Electron baseline runs the web content with no Node, no preload and the browser sandbox on.
import assert from "node:assert/strict";
import test from "node:test";
import { CSP, windowOptions } from "../config.mjs";

test("web preferences are hardened", () => {
  const prefs = windowOptions().webPreferences;
  assert.equal(prefs.contextIsolation, true);
  assert.equal(prefs.sandbox, true);
  assert.equal(prefs.nodeIntegration, false);
  assert.equal(prefs.nodeIntegrationInSubFrames, false);
  assert.equal(prefs.webSecurity, true);
  assert.equal(prefs.webviewTag, false);
  assert.equal("preload" in prefs, false);
});

test("CSP matches the Tauri page CSP without the IPC sources", () => {
  assert.equal(CSP, "default-src 'self'; connect-src 'self' http://127.0.0.1:8000; img-src 'self' data: https://a.tile.openstreetmap.fr https://server.arcgisonline.com; style-src 'self' 'unsafe-inline'; frame-src 'none'; object-src 'none'");
});
