// Local update server for the spike's update checks (#32). Serves latest.json and the signed .app.tar.gz from --dir.
//   ok        serves the archive as built
//   tampered  flips one byte in the middle of the archive (signature no longer matches)
//   interrupt closes the socket after 50% of the archive on the first archive request only
import { readFileSync } from "node:fs";
import { createServer } from "node:http";
import path from "node:path";
import { parseArgs } from "node:util";

const { values } = parseArgs({ options: { mode: { type: "string", default: "ok" }, dir: { type: "string" }, port: { type: "string", default: "8765" } } });
const ARCHIVE = "Trinetra Spike.app.tar.gz";
const archive = readFileSync(path.join(values.dir, ARCHIVE));
const signature = readFileSync(path.join(values.dir, `${ARCHIVE}.sig`), "utf8").trim();
const manifest = JSON.parse(readFileSync(path.join(values.dir, "version.json"), "utf8"));
const port = Number(values.port);

const body = values.mode === "tampered" ? Buffer.from(archive) : archive;
if (values.mode === "tampered") body[Math.floor(body.length / 2)] ^= 0xff;

const latest = JSON.stringify({
  version: manifest.version,
  notes: "spike #32 update test",
  pub_date: "2026-12-12T00:00:00Z",
  platforms: { "darwin-aarch64": { signature, url: `http://127.0.0.1:${port}/${encodeURIComponent(ARCHIVE)}` } },
});

let archiveRequests = 0;
createServer((request, response) => {
  const pathname = decodeURIComponent(new URL(request.url, "http://x").pathname);
  console.error(`update-server(${values.mode}): ${request.method} ${pathname}`);
  if (pathname === "/latest.json") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(latest);
    return;
  }
  if (pathname === `/${ARCHIVE}`) {
    archiveRequests += 1;
    response.writeHead(200, { "Content-Type": "application/gzip", "Content-Length": body.length });
    if (values.mode === "interrupt" && archiveRequests === 1) {
      response.write(body.subarray(0, Math.floor(body.length / 2)), () => response.socket.destroy());
      return;
    }
    response.end(body);
    return;
  }
  response.writeHead(404);
  response.end();
}).listen(port, "127.0.0.1", () => console.error(`update-server(${values.mode}) on ${port}`));
