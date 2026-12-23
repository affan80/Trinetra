// Sign-out must not report success while the token is still stored (#121 item 2).
import assert from "node:assert/strict";
import test from "node:test";
import { signOut } from "./session.ts";

test("signOut resolves to null when the token is cleared", async () => {
  let cleared = false;
  assert.equal(await signOut({ clear: async () => { cleared = true; } }), null);
  assert.equal(cleared, true);
});

test("signOut returns a message when clearing the token fails", async () => {
  const message = await signOut({ clear: async () => { throw new Error("keychain locked"); } });
  assert.match(message, /could not sign out/i);
});
