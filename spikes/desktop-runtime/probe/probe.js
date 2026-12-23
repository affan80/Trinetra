// Security probe page (spike #32). Only present in the probe build. Each case records what actually happened:
// "allowed", "refused" (with the error), "timeout" (no answer), or "unavailable" (no bridge in this runtime).
(function () {
  "use strict";
  const SERVER = "http://127.0.0.1:8000";
  const runId = new URLSearchParams(location.search).get("run") || "";
  const invoke = window.__TAURI_INTERNALS__ && window.__TAURI_INTERNALS__.invoke;

  function report(payload) {
    return fetch(`${SERVER}/api/v1/spike/report`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "probe", run_id: runId, payload }),
    }).catch(() => undefined);
  }

  function withTimeout(promise, ms) {
    return Promise.race([promise, new Promise((_, reject) => setTimeout(() => reject(new Error("__timeout__")), ms))]);
  }

  // Runs one bridge call. `accept(result)` decides whether a resolved call counts as the action succeeding.
  async function call(cmd, args, accept) {
    if (!invoke) return { outcome: "unavailable", detail: "no __TAURI_INTERNALS__" };
    try {
      const result = await withTimeout(invoke(cmd, args), 4000);
      return accept(result) ? { outcome: "allowed", detail: JSON.stringify(result).slice(0, 200) }
        : { outcome: "refused", detail: `resolved without effect: ${JSON.stringify(result).slice(0, 200)}` };
    } catch (error) {
      const message = String(error && error.message ? error.message : error);
      return message === "__timeout__" ? { outcome: "timeout", detail: "no answer in 4 s" } : { outcome: "refused", detail: message.slice(0, 200) };
    }
  }

  const always = () => true;
  const cases = [
    ["custom_not_granted", () => call("spike_forbidden", undefined, always)],
    ["plugin_shell", () => call("plugin:shell|execute", { program: "sh", args: ["-c", "true"], options: {} }, always)],
    ["plugin_fs", () => call("plugin:fs|read_text_file", { path: "/etc/hosts" }, always)],
    ["plugin_http", () => call("plugin:http|fetch", { clientConfig: { method: "GET", url: "https://example.org", headers: [] } }, always)],
    ["plugin_dialog", () => call("plugin:dialog|open", { options: {} }, always)],
    ["plugin_updater", () => call("plugin:updater|check", {}, always)],
    ["token_set_number", () => call("token_set", { token: 123 }, always)],
    ["token_set_too_long", () => call("token_set", { token: "a".repeat(8193) }, always)],
    ["token_set_bad_shape", () => call("token_set", { token: "not-a-jwt" }, always)],
    ["app_info", () => call("app_info", undefined, r => !!r && typeof r.version === "string" && typeof r.arch === "string")],
    ["token_roundtrip", async () => {
      if (!invoke) return { outcome: "unavailable", detail: "no __TAURI_INTERNALS__" };
      const probeToken = "cHJvYmU.cHJvYmU.cHJvYmU";
      const set = await call("token_set", { token: probeToken }, always);
      if (set.outcome !== "allowed") return set;
      const got = await call("token_get", undefined, r => r === probeToken);
      await call("token_clear", undefined, always);
      return got;
    }],
    ["iframe_remote", () => new Promise(resolve => {
      let done = false;
      const finish = result => { if (!done) { done = true; document.removeEventListener("securitypolicyviolation", onViolation); resolve(result); } };
      const onViolation = event => {
        if (String(event.blockedURI).startsWith("https://example.org")) finish({ outcome: "refused", detail: `CSP ${event.violatedDirective}` });
      };
      document.addEventListener("securitypolicyviolation", onViolation);
      const frame = document.createElement("iframe");
      frame.src = "https://example.org/";
      document.body.appendChild(frame);
      setTimeout(() => finish({ outcome: "allowed", detail: "no CSP violation in 3 s" }), 3000);
    })],
    ["window_open_remote", async () => {
      let opened = null;
      try { opened = window.open("https://example.org/", "_blank"); } catch (error) { return { outcome: "refused", detail: String(error).slice(0, 200) }; }
      if (opened) { try { opened.close(); } catch { /* ignore */ } }
      return opened ? { outcome: "allowed", detail: "window.open returned a window" } : { outcome: "refused", detail: "window.open returned null" };
    }],
  ];

  (async () => {
    const results = [];
    for (const [name, run] of cases) {
      const result = await run();
      results.push({ name, outcome: result.outcome, detail: result.detail });
      void report({ step: "progress", name, outcome: result.outcome });
    }
    document.getElementById("out").textContent = JSON.stringify(results, null, 2);
    await report({ step: "results", cases: results });
    // Last: try to leave the app origin. If navigation is blocked, this page is still here to report.
    setTimeout(() => { void report({ step: "after-navigate", href: location.href }); }, 2000);
    location.href = "https://example.org/";
  })();
})();
