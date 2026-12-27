import { changedAgent } from "../accounts/execution";
import type { WorkItem } from "../api/operations";
import type { Trial } from "../local/studio";
import { serverTrial } from "../workspace/workspace-records";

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

type Translate = (en: string, zh: string) => string;

// Mirror backend/app/execution/testnet.py only after the server identifies the execution mode.
const minUsd = 10,
  maxUsd = 1000;
function amountMessage(tr: Translate, low = minUsd, high = maxUsd) {
  return tr(
    "Testnet requires " + low + "–" + high + " USD per order. Change the amount and review again.",
    "Testnet 每笔金额须为 " + low + "–" + high + " USD，请修改金额后重新复核。",
  );
}
function changedMessage(tr: Translate) {
  return tr(
    "Account changed. Request a new review before publishing.",
    "绑定账户已变更，请重新复核后发布。",
  );
}

export function reviewBlock(
  spec: WorkItem["spec"],
  address: string | null | undefined,
  tr: Translate,
  agentId?: string | null,
) {
  if (spec.executionMode !== "testnet") return;
  if (changedAgent(spec, agentId))
    return tr(
      "Signing authority changed. Request a new review.",
      "签名授权已变更，请重新申请复核。",
    );
  if (accountChanged(spec, address)) return changedMessage(tr);
  if (
    spec.amount == null ||
    !Number.isFinite(spec.amount) ||
    spec.amount < minUsd ||
    spec.amount > maxUsd
  )
    return amountMessage(tr);
  if (spec.account === undefined || spec.account === "")
    return tr(
      "The reviewed account is unknown. Request a new review.",
      "无法核实原复核账户，请重新申请复核。",
    );
}

// Only translate explicit refusals. Transport errors have an unknown outcome.
export function publicationRefusal(status: number, detail: string, tr: Translate) {
  if (status === 409 && detail === "The Testnet account changed after this review. Review again.")
    return changedMessage(tr);
  if (status !== 422) return;
  const range = /^Hyperliquid Testnet orders must be between (\d+) and (\d+) USD/.exec(detail);
  if (range) return amountMessage(tr, Number(range[1]), Number(range[2]));
}

export type ManagementMode = "testnet" | "simulation" | "legacy";
export type ProfitFilter = "all" | "profit" | "loss";

// A Testnet strategy may also have a shadow simulation. Never use that value for its card.
export function ledgerNet(item: WorkItem) {
  const mode = item.spec.executionMode;
  const net =
    mode === "testnet" ? item.testnet?.net : mode === "simulation" ? item.result.net : null;
  return net != null && net !== "" && Number.isFinite(Number(net)) ? Number(net) : undefined;
}

export function matchesProfit(filter: ProfitFilter, value?: number | null) {
  if (filter === "all") return true;
  return value != null && Number.isFinite(value) && (filter === "profit" ? value > 0 : value < 0);
}

export function managementBoard(
  board: ReturnType<typeof strategyBoard>,
  mode: ManagementMode,
  profit: ProfitFilter,
) {
  const show = (item: WorkItem) =>
    (item.spec.executionMode ?? "legacy") === mode && matchesProfit(profit, ledgerNet(item));
  return {
    experiments: board.experiments.filter((trial) => matchesProfit(profit, trial.result?.net)),
    current: board.current.filter(show),
    archived: board.archived.filter(show),
  };
}
