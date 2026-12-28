import { research } from "./research";
export type LinkItem = { title: string; url: string; date: string };
type Detail = {
  symbol?: string;
  status?: string;
  strategy?: string;
  alert?: string;
  executionMode?: "simulation" | "testnet";
  items?: LinkItem[];
  price?: string;
  source?: string;
  newCount?: number;
  net?: string;
  quantity?: string;
  leverage?: number;
  cross?: boolean;
  cash?: string;
  canEnter?: boolean;
  change?: string;
  points?: [string, number][];
  changes?: { day: string; side: string; price: string }[];
  oid?: string | number;
  twapId?: string;
  reason?: string;
  totalSz?: string;
  avgPx?: string;
  fills?: unknown[];
  count?: number;
  expiresAt?: string;
  checkedAt?: string;
  activeSince?: string;
  recent?: Finding | null;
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
  created?: string;
  updated?: string;
  question?: string;
  startedAt?: string | null;
  session_id?: string | null;
  execution?: {
    id: string;
    state: string;
    result: { totalSz?: string; avgPx?: string; oid?: number | string; reason?: string };
  } | null;
  testnet?: { quantity: string; due: string; net: string | null; busy: boolean } | null;
  error?: string;
  due: string;
  source_id?: string;
  operation?: string;
  spec: {
    agentId?: string | null;
    query?: string;
    source?: string;
    account?: string | null;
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
    side?: "buy" | "sell" | "long" | "short";
    crossing?: boolean;
    usd?: number;
    quantity?: string;
    leverage?: number;
    cross?: boolean;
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
    agentId?: string | null;
    action: "order" | "cancel" | "modify" | "cancel_all" | "leverage" | "twap" | "twap_cancel";
    market?: "perp" | "spot";
    asset?: number;
    base?: string;
    quote?: string;
    minutes?: number;
    randomize?: boolean;
    twapId?: string;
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
export type OpLink = Pick<Op, "id" | "kind" | "operation" | "revision"> & { tracking?: boolean };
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
  researchOnly?: boolean;
  items: WorkItem[];
  trades: Trade[];
  events: WorkEvent[];
  notifications: WorkEvent[];
  unread: number;
  address?: string | null;
  signing: boolean;
  agentId?: string | null;
};
// Discard account data before sharing the snapshot with navigation, search,
// chat and notifications. A stale or mixed-version API must not enable trading.
export function workspaceOperations(next: Ops, researchOnly = false): Ops {
  const notifications = next.notifications ?? [];
  if (!researchOnly && !next.researchOnly)
    return { ...next, researchOnly: false, notifications, unread: next.notifications ? next.unread : 0 };
  const items = next.items.filter((item) =>
    item.kind === "idea" || item.kind === "task" ||
    (item.kind === "alert" && !item.spec.side && !item.execution),
  );
  const alerts = new Set(items.filter((i) => i.kind === "alert").map((i) => i.id));
  const visible = (event: WorkEvent) =>
    ["experiment", "idea", "task"].includes(event.kind) ||
    (event.kind === "alert" && alerts.has(event.ref));
  const feed = notifications.filter(visible);
  return {
    researchOnly: true,
    signing: false,
    trades: [],
    items,
    events: (next.events ?? []).filter(visible),
    notifications: feed,
    unread: feed.filter((event) => event.unread).length,
  };
}

export type Balance = {
  network?: string;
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
    return { id: action.id, kind: action.kind, operation: action.operation, revision: action.revision,
      ...(action.operation === "delete" && action.spec ? { tracking: action.kind === "alert" && !!action.spec.side } : {}) };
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
      (s.basis === "utc_open" ? (s.direction === "above" ? "+" : "−") + s.threshold + "%" : "$" + s.threshold)
    );
  return s.name || s.symbol || i.id;
}
export { tradeLabel } from "../accounts/execution";
