import { useEffect, useState } from "react";
import { parseRoute } from "../../lib/local/demo";
import { settingsTab, type SettingsTab } from "../../lib/workspace/preferences";

// The URL hash is the route. Settings keep the page they were opened from in history state.
export function useRoute(openSearch: () => void, closeMenu: () => void) {
  const [route, setRoute] = useState("overview");
  const [settings, setSettings] = useState<SettingsTab>();
  useEffect(() => {
    const sync = () => {
      if (!location.hash) return;
      let path = parseRoute(location.hash);
      if (path.split("/")[0] === "activity") {
        history.replaceState(history.state, "", "#overview");
        path = "overview";
      }
      const tab = settingsTab(path);
      setSettings(tab);
      if (!tab) setRoute(path);
      else if (typeof history.state?.settingsFrom === "string")
        setRoute(history.state.settingsFrom);
    };
    sync();
    window.addEventListener("hashchange", sync);
    const wide = window.matchMedia("(min-width:1051px)");
    wide.addEventListener("change", closeMenu);
    const keys = (e: KeyboardEvent) => {
      if (!location.hash) return;
      if (e.key === "Escape") closeMenu();
      if (
        e.key === "/" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        !document.querySelector("dialog[open],.settings-page") &&
        !(e.target as HTMLElement).closest("input,textarea,select,[contenteditable]")
      ) {
        const input = document.querySelector<HTMLInputElement>(".lab-search input");
        if (input) {
          e.preventDefault();
          input.focus();
        }
      }
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "k" &&
        !document.querySelector("dialog[open], .settings-page")
      ) {
        e.preventDefault();
        openSearch();
      }
    };
    window.addEventListener("keydown", keys);
    return () => {
      window.removeEventListener("hashchange", sync);
      wide.removeEventListener("change", closeMenu);
      window.removeEventListener("keydown", keys);
    };
  }, [openSearch, closeMenu]);
  return { route, setRoute, settings, setSettings };
}
