// Static configuration check for the Tauri spike (spike #32): what the shipped config grants, read from the files.
// Usage: node scripts/static-check.mjs [--out file.json]
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const tauri = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../tauri");
const read = file => readFileSync(path.join(tauri, file), "utf8");
const FIVE = ["allow-token-get", "allow-token-set", "allow-token-clear", "allow-open-evidence-file", "allow-app-info"];
const BRIDGE = ["token_get", "token_set", "token_clear", "open_evidence_file", "app_info"];

const capabilityFiles = readdirSync(path.join(tauri, "src-tauri/capabilities")).filter(f => f.endsWith(".json"));
const capabilities = capabilityFiles.map(f => ({ file: f, text: read(`src-tauri/capabilities/${f}`) }));
const main = JSON.parse(read("src-tauri/capabilities/main.json"));
const cargo = read("src-tauri/Cargo.toml");
const conf = JSON.parse(read("src-tauri/tauri.conf.json"));
const csp = conf.app?.security?.csp ?? "";
const hook = read("isolation/index.js");
const hookCommands = [...(/const ALLOWED = Object\.freeze\(\{([\s\S]*?)\}\);/.exec(hook)?.[1] ?? "").matchAll(/^\s*([a-z_]+):/gm)].map(m => m[1]);

const checks = [
  ["no capability grants remote URLs", capabilities.every(c => !c.text.includes('"remote"')), capabilityFiles.join(", ")],
  ["only one capability file", capabilityFiles.length === 1, capabilityFiles.join(", ")],
  ["capability is local and for the main window only", main.local === true && JSON.stringify(main.windows) === '["main"]', JSON.stringify({ local: main.local, windows: main.windows })],
  ["capability grants exactly the five bridge permissions", JSON.stringify([...main.permissions].sort()) === JSON.stringify([...FIVE].sort()), JSON.stringify(main.permissions)],
  ["no shell/fs/http/process plugin crate", !/tauri-plugin-(shell|fs|http|process)\b/.test(cargo), (cargo.match(/tauri-plugin-[a-z-]+/g) ?? []).join(", ")],
  ["isolation pattern on", conf.app?.security?.pattern?.use === "isolation", JSON.stringify(conf.app?.security?.pattern)],
  ["CSP has frame-src 'none'", csp.includes("frame-src 'none'"), csp],
  ["CSP has object-src 'none'", csp.includes("object-src 'none'"), csp],
  ["CSP allows no remote script", !/script-src/.test(csp) && /default-src 'self'/.test(csp), "script-src falls back to default-src 'self'"],
  ["isolation hook forwards exactly the five bridge commands", JSON.stringify([...hookCommands].sort()) === JSON.stringify([...BRIDGE].sort()), hookCommands.join(", ")],
  ["no windows declared in config (created in Rust with navigation guards)", Array.isArray(conf.app?.windows) && conf.app.windows.length === 0, JSON.stringify(conf.app?.windows)],
].map(([name, pass, detail]) => ({ name, pass, detail }));

const summary = { at: new Date().toISOString(), pass: checks.every(c => c.pass), checks };
const { values } = parseArgs({ options: { out: { type: "string" } } });
const text = JSON.stringify(summary, null, 2);
if (values.out) writeFileSync(values.out, text + "\n");
console.log(text);
process.exit(summary.pass ? 0 : 1);
