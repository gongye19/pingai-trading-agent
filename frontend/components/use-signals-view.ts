import { useEffect, useState } from "react";
export function useSignalsView({
  go,
  search,
  view,
}: {
  go: (path: string) => void;
  search: (q: string) => void;
  view: string;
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
    setTarget((prev) => ({ id: key, run, revision: prev.revision + 1 }));
  }
  // Server cards live on the board (strategies) or the signal tabs (tasks and alerts).
  function showServer(kind: string, ref: string) {
    search("");
    setTarget((prev) => ({ id: "", revision: prev.revision + 1 }));
    if (kind === "strategy") go("strategies");
    else if (kind === "alert") go("tracking");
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
