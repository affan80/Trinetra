// Process memory for the spike measurements (#32), from `ps` (RSS in KiB). Every function takes a process table so it
// can be tested; the default is the live table.
import { spawnSync } from "node:child_process";

/** Parses `ps -axo pid=,ppid=,rss=,comm=`: pid, parent pid, RSS in KiB and command (which may contain spaces). */
export function parsePs(text) {
  return text.split("\n").map(line => line.trim()).filter(Boolean).map(line => {
    const [pid, ppid, rss, ...comm] = line.split(/\s+/);
    return { pid: Number(pid), ppid: Number(ppid), rssKb: Number(rss), comm: comm.join(" ") };
  });
}

export function processTable() {
  return parsePs(spawnSync("ps", ["-axo", "pid=,ppid=,rss=,comm="], { encoding: "utf8" }).stdout);
}

/** WebKit helper processes (WKWebView runs pages out of process, owned by launchd, not by the app). */
export const isWebKitHelper = p => /com\.apple\.WebKit\./.test(p.comm);

export function webKitPids(table = processTable()) {
  return new Set(table.filter(isWebKitHelper).map(p => p.pid));
}

function total(procs) {
  return {
    rssMb: procs.reduce((sum, p) => sum + p.rssKb, 0) / 1024,
    processes: procs.map(p => ({ pid: p.pid, comm: p.comm.split("/").pop(), rssMb: +(p.rssKb / 1024).toFixed(1) })),
  };
}

/** Electron: the main process and all of its descendants. */
export function treeRss(rootPid, table = processTable()) {
  if (!table.some(p => p.pid === rootPid)) return total([]);
  const members = new Set([rootPid]);
  for (let grew = true; grew;) {
    grew = false;
    for (const p of table) if (!members.has(p.pid) && members.has(p.ppid)) { members.add(p.pid); grew = true; }
  }
  return total(table.filter(p => members.has(p.pid)));
}

/** Tauri: the app process plus the WebKit helpers that were not running before it launched. */
export function tauriRss(appPid, webKitBefore, table = processTable()) {
  return total(table.filter(p => p.pid === appPid || (isWebKitHelper(p) && !webKitBefore.has(p.pid))));
}

/** Other apps that host WebKit content and would blur the Tauri helper attribution. */
export function otherWebKitApps(table = processTable()) {
  return table.filter(p => /\/(Safari|Mail|Messages|Notes)\.app\/Contents\/MacOS\//.test(p.comm)).map(p => p.comm.split("/").pop());
}
