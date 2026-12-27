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
  const [target, setTarget] = useState<{
    id: string;
    page?: string;
    eventId?: number;
    run?: number;
    revision: number;
  }>({
    id: "",
    revision: 0,
  });
  useEffect(() => {
    setTarget((prev) =>
      prev.id && prev.page !== view ? { id: "", revision: prev.revision } : prev,
    );
  }, [view]);
  function focus(key: string, run?: number) {
    search("");
    setTarget((prev) => ({
      id: key ? "legacy-" + key : "",
      page: "signals",
      run,
      revision: prev.revision + 1,
    }));
  }
  // Old chat and notification links contain a kind and ID, not the order terms.
  function showServer(kind: string, ref: string, eventId?: number) {
    search("");
    const page =
      kind === "task" || kind === "alert"
        ? monitorTarget(items, kind, ref)
        : kind === "strategy"
          ? "strategies"
          : kind === "trade" || kind === "account"
            ? "accounts"
            : kind === "idea"
              ? "ideas"
              : kind === "experiment"
                ? "experiments"
                : undefined;
    if (!page) return;
    setTarget((prev) => ({ id: "work-" + ref, page, eventId, revision: prev.revision + 1 }));
    go(page);
  }
  return { target, focus, showServer };
}
