// Spike #32 Electron baseline: path rules for the app:// scheme. Same table as frontend/lib/desktop.ts
// (rewriteAppPath) and the Tauri shell (protocol.rs); the test reads the shared table from the frontend.
import path from "node:path";

export const APP_ORIGIN = "app://trinetra";
const MAX_START_PATH = 2048;

function decodeOnce(text) {
  try { return decodeURIComponent(text); } catch { return null; }
}

function isSafePath(pathname) {
  const decoded = decodeOnce(pathname);
  if (decoded === null) return false;
  for (const form of [pathname, decoded]) {
    if (form.includes("\\") || form.includes("\0")) return false;
    if (form.split("/").includes("..")) return false;
  }
  return true;
}

export function resolve(pathname) {
  if (!isSafePath(pathname)) return "/404.html";
  if (pathname.startsWith("/incidents/") && pathname !== "/incidents/") return "/incidents/_/index.html";
  if (pathname === "/") return "/index.html";
  const last = pathname.slice(pathname.lastIndexOf("/") + 1);
  if (last.includes(".")) return pathname;
  return `${pathname.replace(/\/+$/, "")}/index.html`;
}

/** File for a resolved path: decoded once, and never outside `dist`. Null when it cannot be served. */
export function assetPath(dist, resolved) {
  const decoded = decodeOnce(resolved);
  if (decoded === null) return null;
  const file = path.join(dist, decoded);
  return file.startsWith(dist + path.sep) ? file : null;
}

export function isAppUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "app:" && parsed.host === "trinetra";
  } catch {
    return false;
  }
}

/** Start path from TRINETRA_START_PATH, same rules as the Tauri shell; anything doubtful becomes "/". */
export function startPath(raw) {
  if (!raw || raw.length > MAX_START_PATH) return "/";
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.includes("://")) return "/";
  if (/[\s\u0000-\u001f\u007f\\]/.test(raw)) return "/";
  const pathname = raw.split(/[?#]/, 1)[0];
  return isSafePath(pathname) ? raw : "/";
}
