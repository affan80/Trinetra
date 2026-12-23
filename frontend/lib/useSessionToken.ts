// The signed-in session token, read through tokenStore so the Tauri build gets it from the OS keychain (#121 item 3).
import { useEffect, useState } from "react";
import { tokenStore } from "./tokenStore";

export function useSessionToken(): { token: string | null; loaded: boolean } {
  const [state, setState] = useState<{ token: string | null; loaded: boolean }>({ token: null, loaded: false });
  useEffect(() => {
    let active = true;
    tokenStore.get()
      .then(token => { if (active) setState({ token, loaded: true }); })
      .catch(() => { if (active) setState({ token: null, loaded: true }); });
    return () => { active = false; };
  }, []);
  return state;
}
