// Session helpers shared by the pages.
type TokenClearer = { clear(): Promise<void> };

/** Removes the stored token. Returns null when it is gone, or a message to show when it is still stored (a keychain
 * error in the desktop build): the caller must then keep the user signed in rather than claim success (#121 item 2). */
export async function signOut(store: TokenClearer): Promise<string | null> {
  try {
    await store.clear();
    return null;
  } catch {
    return "Could not sign out: the session token could not be removed. Try again.";
  }
}
