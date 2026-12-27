import { useEffect, useState } from "react";
import { id, label, makeRule, marketOf, type Asset, type Rule } from "../lib/demo";
import type { Job } from "../lib/studio";
import type { Save } from "./use-local-actions";

// Signals page state: the focused card and the task or alert being edited.
export function useSignalsView({
  save,
  go,
  open,
  search,
  view,
  initial,
}: {
  save: Save;
  go: (to: string) => void;
  open: (modal: string) => void;
  search: (q: string) => void;
  view: string;
  initial: Asset;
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
  const [job, setJob] = useState<Job>();
  const [draft, setDraft] = useState<Rule>(makeRule("NVDA"));
  function focus(key: string, run?: number) {
    search("");
    setTarget((prev) => ({ id: key, run, revision: prev.revision + 1 }));
  }
  function startJob(j: Job) {
    setJob(j);
    open("job");
  }
  function newAlert(symbol: Asset = initial) {
    setDraft(makeRule(symbol));
    open("signal");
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
  function saveJob(j: Job) {
    search("");
    focus(j.id);
    save(
      (prev) => ({ jobs: [j, ...prev.jobs.filter((x) => x.id !== j.id)] }),
      "signal",
      "Signal saved",
      j.title + " · Local schedule only.",
      undefined,
      j.market,
    );
    if (view !== "ai") go("signals");
  }
  function createAlert(rule: Rule) {
    const { symbol, direction, pct } = rule;
    const alertId = id();
    save(
      (prev) => ({
        signals: [
          { id: alertId, symbol, direction, pct, active: true, createdAt: Date.now() },
          ...prev.signals,
        ],
      }),
      "signal",
      "Signal created",
      label(rule) + " from day open. No strategy was changed.",
      undefined,
      marketOf(rule.symbol),
    );
    search("");
    setTarget((prev) => ({ id: alertId, revision: prev.revision + 1 }));
    go("tracking");
  }
  return {
    target,
    job,
    draft,
    focus,
    startJob,
    newAlert,
    showServer,
    saveJob,
    createAlert,
  };
}
