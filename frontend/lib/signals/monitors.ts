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

export function signalMove(
  snapshot: WorkItem,
  current: WorkItem | undefined,
  lane: "active" | "paused",
) {
  if (
    !current ||
    snapshot.id !== current.id ||
    snapshot.kind !== current.kind ||
    snapshot.revision !== current.revision ||
    snapshot.state !== current.state ||
    monitorPage(snapshot) !== "signals" ||
    monitorPage(current) !== "signals"
  )
    return;
  if (current.state === "active" && lane === "paused") return "pause";
  if (current.state === "paused" && lane === "active") return "resume";
}

type Translate = (en: string, zh: string) => string;

export function monitorName(item: WorkItem, tr: Translate) {
  const s = item.spec;
  if (item.kind === "task") {
    const title = (s.name?.trim() || s.query?.trim() || tr("Scheduled report", "定时报告")).replace(
      /\s+/g,
      " ",
    );
    const chars = Array.from(title);
    return chars.length > 36 ? chars.slice(0, 35).join("") + "…" : title;
  }
  const ticker = s.symbol || "—";
  const symbol = s.side ? ticker : signalLabel(item, ticker).title;
  const above = s.direction === "above";
  const action =
    s.side === "buy" ? tr("Buy ", "买入 ") : s.side === "sell" ? tr("Sell ", "卖出 ") : "";
  return (
    action +
    symbol +
    (s.basis === "utc_open"
      ? (above ? " ↑ " : " ↓ ") + s.threshold + tr("% vs UTC open", "% · 较 UTC 开盘")
      : (above ? " ≥ $" : " ≤ $") + s.threshold)
  );
}

export function monitorContent(item: WorkItem, tr: Translate) {
  const s = item.spec;
  if (item.kind === "task") {
    const query = s.query || s.name || "—";
    return tr(
      "Search for “" + query + "” and report new results.",
      "定时搜索“" + query + "”，汇报新增结果。",
    );
  }
  const above = s.direction === "above";
  const target =
    s.basis === "utc_open"
      ? tr(
          (above ? "rises" : "falls") + " at least " + s.threshold + "% from the UTC open",
          "较 UTC 开盘价" + (above ? "上涨" : "下跌") + "至少 " + s.threshold + "%",
        )
      : tr(
          (above ? "is at or above $" : "is at or below $") + s.threshold,
          "价格" + (above ? "达到或超过 $" : "降至或低于 $") + s.threshold,
        );
  const trigger = (s.symbol || "—") + " " + target;
  if (!s.side) return tr("Notify me when " + trigger + ".", "当 " + trigger + " 时提醒我。");
  const size = s.quantity != null ? s.quantity + " " + s.symbol : "$" + s.usd;
  return tr(
    "When " + trigger + ", try to " + (s.side === "buy" ? "buy " : "sell ") + size + " on Testnet.",
    "当 " + trigger + " 时，在 Testnet 尝试" + (s.side === "buy" ? "买入 " : "卖出 ") + size + "。",
  );
}
