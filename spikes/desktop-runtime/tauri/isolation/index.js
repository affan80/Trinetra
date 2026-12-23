// Tauri isolation hook (spike #32). Every IPC message from the main frame passes through here before it is
// encrypted and sent to Rust. Only the five bridge commands, with the expected arguments, are forwarded;
// anything else is dropped (the hook throws, so no message reaches Rust). Rust and the capability still
// enforce the same rules; this is a second gate.
const MAX_TOKEN_BYTES = 8192;

const isPlainObject = (value) =>
  typeof value === "object" && value !== null && Object.getPrototypeOf(value) === Object.prototype;

const hasExactKeys = (value, keys) => {
  if (!isPlainObject(value)) return false;
  const own = Object.keys(value);
  return own.length === keys.length && keys.every((key) => own.includes(key));
};

const noArgs = (args) => args === undefined || hasExactKeys(args, []);

const ALLOWED = Object.freeze({
  token_get: noArgs,
  token_clear: noArgs,
  open_evidence_file: noArgs,
  app_info: noArgs,
  token_set: (args) =>
    hasExactKeys(args, ["token"]) &&
    typeof args.token === "string" &&
    new TextEncoder().encode(args.token).length <= MAX_TOKEN_BYTES,
});

window.__TAURI_ISOLATION_HOOK__ = (message) => {
  const cmd = message && message.cmd;
  const check = typeof cmd === "string" && Object.prototype.hasOwnProperty.call(ALLOWED, cmd) ? ALLOWED[cmd] : null;
  if (!check || !check(message.payload)) {
    throw new Error(`isolation: dropped IPC message for ${typeof cmd === "string" ? cmd.slice(0, 64) : typeof cmd}`);
  }
  return message;
};
