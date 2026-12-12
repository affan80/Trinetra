// Spike #32 Electron baseline: window options and page CSP (the Tauri CSP minus its IPC sources).
export const SERVER_ORIGIN = "http://127.0.0.1:8000";

export const CSP = [
  "default-src 'self'",
  `connect-src 'self' ${SERVER_ORIGIN}`,
  "img-src 'self' data: https://a.tile.openstreetmap.fr https://server.arcgisonline.com",
  "style-src 'self' 'unsafe-inline'",
  "frame-src 'none'",
  "object-src 'none'",
].join("; ");

export function windowOptions() {
  return {
    width: 1440,
    height: 900,
    title: "Trinetra Spike (Electron)",
    show: true,
    webPreferences: {
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInSubFrames: false,
      webSecurity: true,
      webviewTag: false,
      spellcheck: false,
    },
  };
}
