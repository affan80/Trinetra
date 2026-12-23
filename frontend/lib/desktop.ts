// Helpers for the desktop (static export) build. Spike #32.
// Web builds (NEXT_PUBLIC_DESKTOP unset) behave exactly as before.
// process.env.NEXT_PUBLIC_* is read at call time so Next can inline it and tests can vary it.

export type TileLayer = "dark" | "street" | "satellite";

export const isDesktop: boolean = process.env.NEXT_PUBLIC_DESKTOP === "1";

const desktopNow = () => process.env.NEXT_PUBLIC_DESKTOP === "1";

export function apiUrl(path: string): string {
  if (!desktopNow()) return `/api/backend/${path}`;
  const origin = (process.env.NEXT_PUBLIC_SERVER_ORIGIN || "http://127.0.0.1:8000").replace(/\/+$/, "");
  return `${origin}/api/v1/${path}`;
}

export function tileUrl(layer: TileLayer): string {
  if (!desktopNow()) return `/api/map-tile/${layer}/{z}/{x}/{y}.${layer === "satellite" ? "jpg" : "png"}`;
  return layer === "satellite"
    ? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
    : "https://a.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png";
}

// Rejects ".." segments (raw or percent-decoded), backslashes, NULs and undecodable input.
function isSafePath(pathname: string): boolean {
  let decoded: string;
  try { decoded = decodeURIComponent(pathname); } catch { return false; }
  if (/[\\\0]/.test(pathname) || /[\\\0]/.test(decoded)) return false;
  return !pathname.split("/").some(seg => seg === "..") && !decoded.split("/").some(seg => seg === "..");
}

// Maps a request pathname onto a file in the static export. Shared by the Tauri and Electron shells.
export function rewriteAppPath(pathname: string): string {
  if (!isSafePath(pathname)) return "/404.html";
  if (pathname.startsWith("/incidents/") && pathname !== "/incidents/") return "/incidents/_/index.html";
  if (pathname === "/") return "/index.html";
  const last = pathname.slice(pathname.lastIndexOf("/") + 1);
  if (last.includes(".")) return pathname;
  return `${pathname.replace(/\/+$/, "")}/index.html`;
}

export function incidentIdFromLocation(pathname: string): string | null {
  const match = /^\/incidents\/([^/]+)\/?$/.exec(pathname);
  return match ? decodeURIComponent(match[1]) : null;
}
