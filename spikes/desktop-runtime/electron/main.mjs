// Spike #32 Electron baseline: the same static export behind app://trinetra, for the comparable measurements only.
// No preload, no IPC, no keychain, no dialog, no updater.
import { app, BrowserWindow, protocol, session } from "electron";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { CSP, windowOptions } from "./config.mjs";
import { APP_ORIGIN, assetPath, isAppUrl, resolve, startPath } from "./protocol.mjs";

const dist = path.join(path.dirname(fileURLToPath(import.meta.url)), "dist");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".woff2": "font/woff2", ".txt": "text/plain" };

protocol.registerSchemesAsPrivileged([{ scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, codeCache: true } }]);

async function serve(request) {
  const url = new URL(request.url);
  const file = url.host === "trinetra" ? assetPath(dist, resolve(url.pathname)) : null;
  const headers = { "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff" };
  try {
    if (!file) throw new Error("not servable");
    const body = await readFile(file);
    return new Response(body, { status: 200, headers: { ...headers, "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream" } });
  } catch {
    const body = await readFile(path.join(dist, "404.html")).catch(() => "not found");
    return new Response(body, { status: 404, headers: { ...headers, "Content-Type": "text/html" } });
  }
}

app.on("web-contents-created", (_event, contents) => {
  contents.on("will-navigate", (event, url) => { if (!isAppUrl(url)) event.preventDefault(); });
  contents.on("will-redirect", (event, url) => { if (!isAppUrl(url)) event.preventDefault(); });
  contents.on("will-attach-webview", event => event.preventDefault());
  contents.setWindowOpenHandler(() => ({ action: "deny" }));
});

app.whenReady().then(() => {
  protocol.handle("app", serve);
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  session.defaultSession.setPermissionCheckHandler(() => false);
  const window = new BrowserWindow(windowOptions());
  void window.loadURL(`${APP_ORIGIN}${startPath(process.env.TRINETRA_START_PATH)}`);
});

app.on("window-all-closed", () => app.quit());
