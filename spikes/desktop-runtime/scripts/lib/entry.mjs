// Entry guard for the spike scripts: true when the module at `metaUrl` is the script node was asked to run.
// Compares file URLs of the resolved path, so paths with spaces, non-ASCII characters or symlinks still match
// (a bare `file://${argv[1]}` comparison skipped main() for those and the check exited 0: #121 item 5).
import { realpathSync } from "node:fs";
import { pathToFileURL } from "node:url";

export function isMain(metaUrl, argv1) {
  if (!argv1) return false;
  try {
    return metaUrl === pathToFileURL(realpathSync(argv1)).href;
  } catch {
    return false;
  }
}
