// Every relative import of the spike scripts must be a file git tracks, or a clean clone (package-twice.sh, CI) cannot
// run them. Regression for scripts/lib/ being swallowed by the Python "lib/" rule in .gitignore (spike #32).
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const scripts = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repo = execFileSync("git", ["-C", scripts, "rev-parse", "--show-toplevel"], { encoding: "utf8" }).trim();

function sources(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === "node_modules" ? [] : sources(full);
    return entry.name.endsWith(".mjs") ? [full] : [];
  });
}

function relativeImports(file) {
  const text = readFileSync(file, "utf8");
  return [...text.matchAll(/\bfrom\s+["'](\.{1,2}\/[^"']+)["']/g)].map(m => path.resolve(path.dirname(file), m[1]));
}

function isTracked(file) {
  try {
    execFileSync("git", ["-C", repo, "ls-files", "--error-unmatch", path.relative(repo, file)], { stdio: "ignore" });
    return true;
  } catch {
    return false;
  }
}

function isIgnored(file) {
  try {
    execFileSync("git", ["-C", repo, "check-ignore", "-q", path.relative(repo, file)], { stdio: "ignore" });
    return true;
  } catch {
    return false;
  }
}

test("no relative import of a spike script is ignored by git", () => {
  const ignored = sources(scripts).flatMap(relativeImports).filter(isIgnored).map(f => path.relative(repo, f));
  assert.deepEqual([...new Set(ignored)], []);
});

test("every relative import of a committed spike script is itself committed", () => {
  const missing = sources(scripts).filter(isTracked).flatMap(relativeImports).filter(f => !isTracked(f)).map(f => path.relative(repo, f));
  assert.deepEqual([...new Set(missing)], []);
});
