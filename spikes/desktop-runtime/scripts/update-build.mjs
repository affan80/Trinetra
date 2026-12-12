// Builds the update-test variants of the Tauri spike (#32) into the update work dir (git-ignored, outside the tree):
//   v002/            0.0.2 signed with key A: Trinetra Spike.app.tar.gz, .sig, version.json
//   v001/            0.0.1 trusting key A (the installed app for every mode)
//   v001-otherkey/   0.0.1 trusting key B (proves the check sees a rejected update)
// Keys are generated once with `tauri signer generate`, empty password, and never leave the work dir.
// Afterwards the normal build (no updater key) is rebuilt so measurements use the shipped configuration.
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { UPDATE_WORK } from "./update-check.mjs";

const tauriDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../tauri");
const bundle = path.join(tauriDir, "src-tauri/target/release/bundle/macos");
const keys = path.join(UPDATE_WORK, "keys");
mkdirSync(keys, { recursive: true });

function run(args, env = {}) {
  const result = spawnSync("npx", ["tauri", ...args], { cwd: tauriDir, stdio: ["ignore", "ignore", "inherit"], env: { ...process.env, ...env } });
  if (result.status !== 0) throw new Error(`tauri ${args.join(" ")} failed`);
}

for (const name of ["a", "b"]) {
  if (!existsSync(path.join(keys, `${name}.key`))) run(["signer", "generate", "--ci", "-p", "", "-w", path.join(keys, `${name}.key`)]);
}
const pub = name => readFileSync(path.join(keys, `${name}.key.pub`), "utf8").trim();
const signing = { TAURI_SIGNING_PRIVATE_KEY: path.join(keys, "a.key"), TAURI_SIGNING_PRIVATE_KEY_PASSWORD: "" };

function build(dir, version, pubkey, withArtifacts) {
  const config = { version, plugins: { updater: { pubkey } }, bundle: { createUpdaterArtifacts: withArtifacts } };
  run(["build", "--bundles", "app", "--config", JSON.stringify(config)], withArtifacts ? signing : {});
  const target = path.join(UPDATE_WORK, dir);
  rmSync(target, { recursive: true, force: true });
  mkdirSync(target, { recursive: true });
  cpSync(path.join(bundle, "Trinetra Spike.app"), path.join(target, "Trinetra Spike.app"), { recursive: true, verbatimSymlinks: true });
  if (withArtifacts) {
    for (const file of ["Trinetra Spike.app.tar.gz", "Trinetra Spike.app.tar.gz.sig"]) cpSync(path.join(bundle, file), path.join(target, file));
    writeFileSync(path.join(target, "version.json"), JSON.stringify({ version }));
  }
  console.log(`built ${dir} (${version})`);
}

build("v002", "0.0.2", pub("a"), true);
build("v001", "0.0.1", pub("a"), false);
build("v001-otherkey", "0.0.1", pub("b"), false);
run(["build", "--bundles", "app"]);
console.log("normal build restored");
