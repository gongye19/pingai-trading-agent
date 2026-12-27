import { monitorTarget } from "../../lib/signals/monitors";
import type { WorkItem } from "../../lib/api/operations";
import { useEffect, useState } from "react";
export function useSignalsView({
  go,
  search,
  view,
  items,
}: {
  go: (path: string) => void;
  search: (q: string) => void;
  view: string;
  items: WorkItem[];
}) {
  // revision remounts the list so a repeated focus on the same card scrolls again.
  const [target, setTarget] = useState<{ id: string; run?: number; revision: number }>({
    id: "",
    revision: 0,
  });
  useEffect(() => {
    if (view !== "tracking" && view !== "signals")
      setTarget((prev) => (prev.id ? { id: "", revision: prev.revision } : prev));
  }, [view]);
  function focus(key: string, run?: number) {
    search("");
    setTarget((prev) => ({ id: key ? "legacy-" + key : "", run, revision: prev.revision + 1 }));
  }
  // Old chat and notification links contain a kind and ID, not the order terms.
  function showServer(kind: string, ref: string) {
    search("");
    if (kind === "task" || kind === "alert") {
      const page = monitorTarget(items, kind, ref);
      setTarget((prev) => ({ id: page ? "work-" + ref : "", revision: prev.revision + 1 }));
      go(page ?? "activity");
      return;
    }
    setTarget((prev) => ({ id: "", revision: prev.revision + 1 }));
    if (kind === "strategy") go("strategies");
    else if (kind === "trade" || kind === "account") go("accounts");
    else if (kind === "idea" || kind === "experiment") go("experiments");
    else {
      go("signals");
    }
    setTimeout(
      () => document.getElementById("work-" + ref)?.scrollIntoView({ block: "center" }),
      150,
    );
  }
  return { target, focus, showServer };
}
