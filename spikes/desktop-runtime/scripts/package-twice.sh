#!/usr/bin/env bash
# Spike #32: build both packaged apps twice, each time from a clean clone of the current commit, and record how long
# each build took and the hashes of the outputs. Usage: scripts/package-twice.sh [results.json]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(git -C "$here" rev-parse --show-toplevel)"
commit="$(git -C "$repo" rev-parse HEAD)"
out="${1:-$here/../measure/results/package-twice.json}"
work="$(mktemp -d "${TMPDIR:-/tmp}/trinetra-package-XXXXXX")"
trap 'rm -rf "$work"' EXIT

now() { python3 -c 'import time; print(int(time.time()*1000))'; }
tree_hash() { (cd "$1" && find . -type f ! -name '.DS_Store' -print0 | LC_ALL=C sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1); }
size_bytes() { echo $(( $(du -sk "$1" | cut -f1) * 1024 )); }

runs=()
for attempt in 1 2; do
  clone="$work/clone-$attempt"
  git clone --quiet --no-hardlinks "$repo" "$clone"
  git -C "$clone" checkout --quiet "$commit"
  start=$(now)
  (cd "$clone/frontend" && npm ci --no-audit --no-fund >/dev/null 2>&1)
  (cd "$clone" && node spikes/desktop-runtime/scripts/export-frontend.mjs >/dev/null 2>&1)
  export_done=$(now)
  (cd "$clone/spikes/desktop-runtime/tauri" && npm ci --no-audit --no-fund >/dev/null 2>&1 && npx tauri build --bundles app,dmg >/dev/null 2>&1)
  tauri_done=$(now)
  (cd "$clone/spikes/desktop-runtime/electron" && npm ci --no-audit --no-fund >/dev/null 2>&1 && npm run package >/dev/null 2>&1)
  electron_done=$(now)
  bundle="$clone/spikes/desktop-runtime/tauri/src-tauri/target/release/bundle"
  tauri_app="$bundle/macos/Trinetra Spike.app"
  dmg="$(ls "$bundle"/dmg/*.dmg | head -1)"
  electron_app="$clone/spikes/desktop-runtime/electron/build/out/Trinetra Spike Electron-darwin-arm64/Trinetra Spike Electron.app"
  runs+=("$(cat <<JSON
{"attempt": $attempt, "export_ms": $((export_done - start)), "tauri_build_ms": $((tauri_done - export_done)), "electron_build_ms": $((electron_done - tauri_done)),
 "tauri_app_bytes": $(size_bytes "$tauri_app"), "tauri_dmg_bytes": $(stat -f %z "$dmg"), "electron_app_bytes": $(size_bytes "$electron_app"),
 "tauri_app_tree_sha256": "$(tree_hash "$tauri_app")", "electron_app_tree_sha256": "$(tree_hash "$electron_app")",
 "tauri_binary_sha256": "$(shasum -a 256 "$tauri_app/Contents/MacOS/trinetra-spike" | cut -d' ' -f1)"}
JSON
)")
  rm -rf "$clone"
done
printf '{"commit": "%s", "at": "%s", "machine": "%s", "runs": [%s,\n%s]}\n' "$commit" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(sysctl -n machdep.cpu.brand_string)" "${runs[0]}" "${runs[1]}" | python3 -m json.tool > "$out"
echo "$out"
