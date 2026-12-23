// Memory attribution for the measurements (spike #32). Pure: every function takes a process table, so the tests
// do not depend on what is running on the machine.
import assert from "node:assert/strict";
import { test } from "node:test";
import { parsePs, tauriRss, treeRss } from "../memory.mjs";

const PS = `
    1     0   10240 /sbin/launchd
  100     1  102400 /Applications/Trinetra Spike Electron.app/Contents/MacOS/Trinetra Spike Electron
  101   100   51200 /Applications/Trinetra Spike Electron.app/Contents/Frameworks/Trinetra Spike Electron Helper (Renderer).app/Contents/MacOS/Trinetra Spike Electron Helper (Renderer)
  102   101   20480 /Applications/x/Helper (GPU)
  200     1   30720 /Applications/Trinetra Spike.app/Contents/MacOS/trinetra-spike
  300     1   81920 /System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.WebContent.xpc/Contents/MacOS/com.apple.WebKit.WebContent
  301     1   40960 /System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.Networking.xpc/Contents/MacOS/com.apple.WebKit.Networking
  302     1   99999 /System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.WebContent.xpc/Contents/MacOS/com.apple.WebKit.WebContent
`;

test("parsePs keeps commands that contain spaces", () => {
  const table = parsePs(PS);
  assert.equal(table.length, 8);
  assert.deepEqual(table[1], { pid: 100, ppid: 1, rssKb: 102400, comm: "/Applications/Trinetra Spike Electron.app/Contents/MacOS/Trinetra Spike Electron" });
});

test("treeRss sums the root and all descendants, not siblings", () => {
  const { rssMb, processes } = treeRss(100, parsePs(PS));
  assert.equal(rssMb, (102400 + 51200 + 20480) / 1024);
  assert.deepEqual(processes.map(p => p.pid).sort(), [100, 101, 102]);
});

test("tauriRss counts the app and only the WebKit helpers that appeared after launch", () => {
  const before = new Set([302]); // a helper that belonged to something else
  const { rssMb, processes } = tauriRss(200, before, parsePs(PS));
  assert.equal(rssMb, (30720 + 81920 + 40960) / 1024);
  assert.deepEqual(processes.map(p => p.pid).sort(), [200, 300, 301]);
});

test("treeRss of a pid that is gone is zero, not an error", () => {
  assert.deepEqual(treeRss(999, parsePs(PS)), { rssMb: 0, processes: [] });
});
