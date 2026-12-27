import { research } from "./research";
export type LinkItem = { title: string; url: string; date: string };
type Detail = {
  items?: LinkItem[];
  price?: string;
  source?: string;
  newCount?: number;
  net?: string;
  quantity?: string;
  cash?: string;
  canEnter?: boolean;
  change?: string;
  points?: [string, number][];
  changes?: { day: string; side: string; price: string }[];
  oid?: string | number;
  reason?: string;
  totalSz?: string;
  avgPx?: string;
  fills?: unknown[];
  count?: number;
  expiresAt?: string;
  recent?: Finding | null;
  recentError?: string | null;
} & Finding;
export type Finding = {
  verdict?: "supported" | "refuted" | "mixed" | "inconclusive";
  summary?: string;
  figures?: { label: string; value: string }[];
  period?: string;
  caveats?: string[];
  sources?: string[];
};
type Base = { id: string; state: string; revision: number; result: Detail };
// Durable work items: research tasks, tracked conditions, Testnet strategies and ideas.
export type WorkItem = Base & {
  kind: "task" | "alert" | "strategy" | "idea";
  session_id?: string | null;
  testnet?: { quantity: string; due: string; net: string | null; busy: boolean } | null;
  error?: string;
  due: string;
  source_id?: string;
  operation?: string;
  spec: {
    query?: string;
    source?: string;
    executionMode?: "simulation" | "testnet";
    symbol?: string;
    direction?: string;
    threshold?: number;
    basis?: string;
    interval?: number;
    dailyAt?: string;
    zone?: string;
    name?: string;
    amount?: number;
    capital?: number;
    hold?: number;
    condition?: string;
    side?: "buy" | "sell";
    usd?: number;
    reduce?: boolean;
    lasts?: "today" | "24h" | "7d" | "30d";
    title?: string;
    hypothesis?: string;
    symbols?: string[];
    days?: number;
    method?: string;
  };
};
// Two-phase Testnet requests. The spec is the server-built draft, never edited by the client.
export type Trade = Base & {
  kind: "trade";
  expires?: string;
  address?: string;
  strategy?: string | null;
  operation?: undefined;
  spec: {
    action: "order" | "cancel" | "modify" | "cancel_all" | "leverage";
    symbol: string;
    side?: string;
    quantity?: string;
    price?: string;
    notional?: string;
    tif?: string;
    oid?: string;
    reduceOnly?: boolean;
    close?: boolean;
    trigger?: string;
    tpsl?: "tp" | "sl";
    leverage?: number;
    cross?: boolean;
    orders?: { coin: string; oid: string }[];
  };
};
export type Op = WorkItem | Trade;
export type OpLink = Pick<Op, "id" | "kind" | "operation" | "revision">;
export type WorkEvent = {
  id: number;
  ref: string;
  kind: string;
  title: string;
  detail: Detail;
  unread: boolean;
  created: string;
};
export type Ops = {
  items: WorkItem[];
  trades: Trade[];
  events: WorkEvent[];
  unread: number;
  address?: string;
  signing: boolean;
};
export type Balance = {
  address: string;
  asOf: number;
  equity: string;
  margin: string;
  available: string;
  positions: Record<string, string>[];
  orders: Order[];
  history: { order: Order; status: string }[];
  fills: {
    coin: string;
    px: string;
    sz: string;
    dir: string;
    time: number;
    oid: number;
    tid: number;
    closedPnl: string;
    fee: string;
  }[];
};
type Order = { coin: string; side: string; limitPx: string; sz: string; oid: number; origSz: string };
export type AlertReplay = {
  source: string;
  start: string;
  end: string;
  validDays: number;
  missingDays: number;
  hits: number;
  net: string | null;
  entries: { date: string; price: string; close: string; net: string | null }[];
  assumption: string;
};

export async function replayAlert(id: string) {
  const data = await research<AlertReplay>("alert-replay", "POST", { id });
  if (!data || !Array.isArray(data.entries) || typeof data.assumption !== "string" ||
      data.validDays + data.missingDays !== 30 || data.hits !== data.entries.length)
    throw new Error("Incomplete replay response");
  return data;
}

// Orders and cancels return a Trade; every other kind returns a WorkItem.
export function prepare<T extends Op = Op>(body: object) {
  return research<T>("prepare", "POST", body);
}
export function command(op: WorkItem, action: string) {
  return research<WorkItem>("command", "POST", { id: op.id, revision: op.revision, action });
}
export function reviewLink(action?: Op): OpLink | undefined {
  if (action?.id)
    return { id: action.id, kind: action.kind, operation: action.operation, revision: action.revision };
}

export type SignalTab = "tasks" | "alerts";
export const tabKind = (tab: SignalTab) => (tab === "alerts" ? "alert" : "task");
// Published server records of one kind. Drafts stay on their review card.
export function serverItems(items: WorkItem[], kind: WorkItem["kind"], query = "") {
  const term = query.trim().toLowerCase();
  return items.filter(
    (i) =>
      i.kind === kind && i.state !== "draft" && JSON.stringify(i.spec).toLowerCase().includes(term),
  );
}

// Short display name for a server record, shared by Home, search and cards.
export function itemName(i: WorkItem) {
  const s = i.spec;
  if (i.kind === "task") return (s.query ?? "") + " · " + (s.source ?? "");
  if (i.kind === "idea") return s.title ?? i.id;
  if (i.kind === "alert")
    return (
      (s.symbol ?? "") +
      (s.direction === "above" ? " ≥ " : " ≤ ") +
      (s.basis === "utc_open" ? s.threshold + "%" : "$" + s.threshold)
    );
  return s.name || s.symbol || i.id;
}
// Worker deliveries the user can open: reports, price checks and strategy notices.
export const triggerKinds = ["task", "alert", "strategy", "idea"];
export function triggers(events: WorkEvent[]) {
  return events.filter(
    (e) => triggerKinds.includes(e.kind) && (e.unread || e.detail.items || e.detail.price),
  );
}

// One plain line for what a Testnet request will do, shared by the card and the dialog.
export function tradeLabel(s: Trade["spec"], tr: (en: string, zh?: string) => string) {
  if (s.action === "cancel") return tr("Cancel order", "撤单") + " #" + s.oid;
  if (s.action === "cancel_all") return tr("Cancel all open orders", "撤销全部挂单") + " · " + s.quantity;
  if (s.action === "leverage")
    return tr("Set leverage", "设置杠杆") + " " + s.leverage + "x · " + (s.cross ? tr("cross", "全仓") : tr("isolated", "逐仓"));
  if (s.action === "modify") return tr("Modify order", "改单") + " #" + s.oid;
  if (s.trigger)
    return (s.tpsl === "tp" ? tr("Take-profit", "止盈") : tr("Stop-loss", "止损")) + " @ " + s.trigger;
  if (s.close) return tr("Close position", "平仓");
  return s.side === "buy"
    ? s.reduceOnly
      ? tr("Buy · close short", "买入 · 平空")
      : tr("Buy", "买入")
    : s.reduceOnly === false
      ? tr("Sell · open short", "卖出 · 开空")
      : tr("Sell · reduce only", "卖出 · 只减仓");
}
