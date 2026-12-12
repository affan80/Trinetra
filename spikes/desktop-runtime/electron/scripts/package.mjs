// Packages the Electron baseline with dist/ inside the ASAR, then flips the hardening fuses (spike #32).
import { cpSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { packager } from "@electron/packager";
import { flipFuses, FuseV1Options, FuseVersion } from "@electron/fuses";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const stage = path.join(root, "build/stage");
const out = path.join(root, "build/out");

rmSync(path.join(root, "build"), { recursive: true, force: true });
mkdirSync(stage, { recursive: true });
for (const file of ["main.mjs", "config.mjs", "protocol.mjs"]) cpSync(path.join(root, file), path.join(stage, file));
cpSync(path.resolve(root, "../dist"), path.join(stage, "dist"), { recursive: true });
writeFileSync(path.join(stage, "package.json"), JSON.stringify({ name: "trinetra-spike-electron", version: "0.0.1", type: "module", main: "main.mjs" }, null, 2));

const [appDir] = await packager({
  dir: stage, out, name: "Trinetra Spike Electron", appBundleId: "org.trinetra.spike.electron",
  platform: "darwin", arch: process.arch, asar: true, overwrite: true, prune: false, electronVersion: "45.7.0",
});
const appPath = path.join(appDir, "Trinetra Spike Electron.app");
await flipFuses(appPath, {
  version: FuseVersion.V1,
  resetAdHocDarwinSignature: true,
  [FuseV1Options.RunAsNode]: false,
  [FuseV1Options.EnableNodeOptionsEnvironmentVariable]: false,
  [FuseV1Options.EnableNodeCliInspectArguments]: false,
  [FuseV1Options.EnableCookieEncryption]: true,
  [FuseV1Options.EnableEmbeddedAsarIntegrityValidation]: true,
  [FuseV1Options.OnlyLoadAppFromAsar]: true,
  [FuseV1Options.GrantFileProtocolExtraPrivileges]: false, // no file:// use; beyond the spec list
});
console.log(appPath);
