// Builds the frontend as a static export into spikes/desktop-runtime/dist/. Spike #32.
// Works on a temp copy so the web build in frontend/ is never touched.
import { spawnSync } from "node:child_process";
import { appendFileSync, cpSync, existsSync, mkdtempSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const frontend = path.join(root, "frontend");
const dist = path.join(root, "spikes/desktop-runtime/dist");
const work = mkdtempSync(path.join(tmpdir(), "trinetra-export-"));

try {
  cpSync(frontend, work, { recursive: true, filter: src => !/[\\/](node_modules|\.next|out)$/.test(src) });
  symlinkSync(path.join(frontend, "node_modules"), path.join(work, "node_modules"), "dir");
  rmSync(path.join(work, "pages/api"), { recursive: true, force: true });
  // Static export needs the dynamic route enumerated. One placeholder page; the real id is read from the URL.
  appendFileSync(path.join(work, "pages/incidents/[id].tsx"), `
export const getStaticPaths = async () => ({ paths: [{ params: { id: "_" } }], fallback: false as const });
export const getStaticProps = async () => ({ props: {} });
`);
  const build = spawnSync("npx", ["next", "build", "--webpack"], {
    cwd: work, stdio: "inherit",
    env: { ...process.env, DESKTOP_EXPORT: "1", TRINETRA_SERVER_ORIGIN: process.env.TRINETRA_SERVER_ORIGIN || "http://127.0.0.1:8000" },
  });
  if (build.status !== 0) throw new Error(`next build failed (${build.status})`);
  if (!existsSync(path.join(work, "out/index.html"))) throw new Error("export produced no out/index.html");
  rmSync(dist, { recursive: true, force: true });
  cpSync(path.join(work, "out"), dist, { recursive: true });
  // Probe build: the same export plus the probe page, nothing else (spike #32, Task 6).
  if (process.env.PROBE === "1") cpSync(path.join(root, "spikes/desktop-runtime/probe"), path.join(dist, "probe"), { recursive: true });
  console.log(`exported to ${dist}`);
} finally {
  rmSync(work, { recursive: true, force: true });
}
