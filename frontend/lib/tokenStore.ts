// Token storage (spike #32). In the Tauri desktop build the token lives in the OS keychain behind the
// token_* bridge commands; everywhere else (web build, Electron baseline) it stays in sessionStorage.
// The full move of all call sites is #33.
import { tokenKey } from "./api";

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

/** Tauri's built-in IPC entry point; absent outside the Tauri webview. */
export function tauriInvoke(): Invoke | null {
  if (typeof window === "undefined") return null;
  const internals = (window as unknown as { __TAURI_INTERNALS__?: { invoke?: Invoke } }).__TAURI_INTERNALS__;
  return internals?.invoke ?? null;
}

export const tokenStore = {
  async get(): Promise<string | null> {
    const invoke = tauriInvoke();
    if (invoke) return ((await invoke("token_get")) as string | null) ?? null;
    return sessionStorage.getItem(tokenKey);
  },
  async set(token: string): Promise<void> {
    const invoke = tauriInvoke();
    if (invoke) await invoke("token_set", { token });
    else sessionStorage.setItem(tokenKey, token);
  },
  async clear(): Promise<void> {
    const invoke = tauriInvoke();
    if (invoke) await invoke("token_clear");
    else sessionStorage.removeItem(tokenKey);
  },
};
