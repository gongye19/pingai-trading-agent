import { useEffect, useState } from "react";
import type { AccountData } from "../../lib/workspace/persist";
import { defaults, preferenceKey, preferences, type Preferences } from "../../lib/workspace/preferences";

// Display preferences live in this browser, one record per account.
export function usePreferences(identity: AccountData | undefined, active: boolean) {
  const key = identity?.id ? preferenceKey + ":" + identity.id : preferenceKey;
  const [prefs, setPrefs] = useState<Preferences>(defaults);
  const [storageError, storageFail] = useState(false);
  useEffect(() => {
    try {
      if (identity && active)
        setPrefs(
          preferences(
            JSON.parse(
              localStorage.getItem(key) ??
                (identity.legacy ? localStorage.getItem(preferenceKey) : null) ??
                JSON.stringify({ language: localStorage.getItem("pingai-landing-language") }),
            ),
          ),
        );
    } catch {
      storageFail(true);
    }
  }, [identity, key, active]);
  useEffect(() => {
    if (!active) return;
    document.documentElement.lang = prefs.language;
    document.title =
      prefs.language === "zh-CN" ? "PingAI · 投资工作区" : "PingAI · Investment workspace";
  }, [prefs.language, active]);
  function update(next: Preferences) {
    setPrefs(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
      storageFail(false);
      return true;
    } catch {
      storageFail(true);
      return false;
    }
  }
  return { prefs, update, storageError };
}
