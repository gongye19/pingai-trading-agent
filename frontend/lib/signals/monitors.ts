import type { WorkEvent, WorkItem } from "../api/operations";

export type MonitorPage = "signals" | "tracking";

// The kind alone cannot distinguish price notifications from conditional orders.
// Use the saved specification, including for links created before this distinction.
export function monitorPage(item: WorkItem): MonitorPage | undefined {
  if (item.state === "draft" || item.state === "deleted") return;
  if (item.kind === "task") return "signals";
  if (item.kind === "alert") return item.spec.side ? "tracking" : "signals";
}

export function monitorTarget(items: WorkItem[], kind: string, ref: string) {
  const item = items.find((i) => i.id === ref && i.kind === kind);
  return item && monitorPage(item);
}

export function monitorGroups(items: WorkItem[], page: MonitorPage, query: string) {
  const term = query.trim().toLowerCase();
  const active: WorkItem[] = [],
    paused: WorkItem[] = [],
    ended: WorkItem[] = [];
  for (const item of items) {
    if (monitorPage(item) !== page) continue;
    const s = item.spec;
    const text = [
      s.symbol,
      s.query,
      s.source,
      s.name,
      s.side,
      s.side === "buy" ? "买入" : s.side === "sell" ? "卖出" : undefined,
      s.direction,
      s.threshold,
      s.usd,
      s.quantity,
      s.leverage && s.leverage + "×",
      s.cross == null ? undefined : s.cross ? "cross 全仓" : "isolated 逐仓",
      s.dailyAt,
      s.basis === "utc_open" ? s.threshold + "%" : undefined,
    ];
    if (term && !text.join(" ").toLowerCase().includes(term)) continue;
    if (item.state === "active") active.push(item);
    else if (item.state === "paused") paused.push(item);
    else ended.push(item);
  }
  return { all: [...active, ...paused, ...ended], active, paused, ended };
}

// notifications is a server-ordered result feed. events is the independent audit log.
export function notificationKind(items: WorkItem[], event: WorkEvent) {
  const d = event.detail;
  switch (event.kind) {
    case "trade":
      return d.alert ? "conditional" : d.strategy ? "automatic" : "direct";
    case "strategy":
      return d.executionMode === "simulation" ? "simulation" : "strategy";
    case "alert":
      return monitorTarget(items, "alert", event.ref) === "tracking" ? "tracking" : "signal";
    case "task":
      return "report";
    case "idea":
      return "idea";
    case "experiment":
      return "backtest";
    default:
      return "other";
  }
}

export function monitorUnread(items: WorkItem[], notifications: WorkEvent[]) {
  const counts = { signals: 0, tracking: 0 };
  for (const e of notifications) {
    if (!e.unread) continue;
    const page =
      e.kind === "trade" && e.detail.alert ? "tracking" : monitorTarget(items, e.kind, e.ref);
    if (page) counts[page]++;
  }
  return counts;
}

export function signalUpdates(items: WorkItem[], notifications: WorkEvent[]) {
  return notifications.filter((e) => monitorTarget(items, e.kind, e.ref) === "signals");
}

// Only shorten a qualified Testnet market in a display label, never an order or a lookup key.
export function signalLabel(item: WorkItem, title: string) {
  const symbol = item.spec.symbol;
  const match = item.kind === "alert" && symbol?.match(/^([a-zA-Z0-9_-]+):([^:]+)$/);
  if (!symbol || !match || !title.startsWith(symbol)) return { title };
  return { title: match[2] + title.slice(symbol.length), market: match[1] + " · Testnet", symbol };
}

export function signalStart(item: WorkItem, history: WorkEvent[]) {
  const start =
    item.startedAt ??
    item.result.activeSince ??
    history.find(
      (e) =>
        e.ref === item.id &&
        e.kind === item.kind &&
        ["Started from chat", "start"].includes(e.title),
    )?.created;
  return start && Number.isFinite(Date.parse(start)) ? start : undefined;
}
