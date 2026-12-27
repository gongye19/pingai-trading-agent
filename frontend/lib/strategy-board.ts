import type { WorkItem } from "./operations";
import type { Trial } from "./studio";
import { serverTrial } from "./workspace-records";

export function eligibleExperiment(t: Trial) {
  return serverTrial(t) && !t.archived && t.state === "Completed" && !!t.result?.fills?.length;
}

// Cancelling an unstarted review releases the experiment. An archived strategy keeps it.
export function publishedStrategy(i: WorkItem) {
  return (
    i.kind === "strategy" &&
    i.state !== "draft" &&
    !(i.state === "cancelled" && !i.result?.activeSince) &&
    !i.id.startsWith("sample-") &&
    !i.source_id?.startsWith("sample-")
  );
}

export function strategyBoard(trials: Trial[], items: WorkItem[], query: string) {
  const term = query.trim().toLowerCase();
  const matches = (...values: unknown[]) => values.join(" ").toLowerCase().includes(term);
  const records = items.filter(publishedStrategy);
  const published = new Set(records.map((i) => i.source_id));
  const experiments = trials.filter(
    (t) =>
      eligibleExperiment(t) &&
      !published.has(t.id) &&
      matches(t.idea, t.remote?.plan.name, t.remote?.plan.symbol),
  );
  const visible = records.filter((i) =>
    matches(i.spec.name, i.spec.symbol, i.spec.condition, i.spec.executionMode),
  );
  const current = visible.filter((i) => i.state === "active" || i.state === "paused");
  return {
    experiments,
    running: current.filter((i) => i.state === "active"),
    current,
    archived: visible.filter((i) =>
      ["cancelled", "failed", "expired", "completed"].includes(i.state),
    ),
  };
}

// A missing property is a legacy record. An explicit null means reviewed while unbound.
export function accountChanged(spec: WorkItem["spec"], address?: string | null) {
  return (
    spec.executionMode === "testnet" &&
    spec.account !== undefined &&
    (spec.account ?? "").toLowerCase() !== (address ?? "").toLowerCase()
  );
}
