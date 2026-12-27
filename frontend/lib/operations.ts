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
};
type Base = { id: string; state: string; revision: number; result: Detail };
// Durable work items: scheduled research, price alerts and forward-tracking strategies.
export type WorkItem = Base & {
  kind: "task" | "alert" | "strategy";
  testnet?: { quantity: string; due: string; net: string | null; busy: boolean } | null;
  error?: string;
  due: string;
  source_id?: string;
  operation?: string;
  spec: {
    query?: string;
    source?: string;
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
    action: "order" | "cancel";
    symbol: string;
    side?: string;
    quantity?: string;
    price?: string;
    notional?: string;
    tif?: string;
    oid?: string;
    reduceOnly?: boolean;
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
  if (i.kind === "alert")
    return (
      (s.symbol ?? "") +
      (s.direction === "above" ? " ≥ " : " ≤ ") +
      (s.basis === "utc_open" ? s.threshold + "%" : "$" + s.threshold)
    );
  return s.name || s.symbol || i.id;
}
// Worker deliveries the user can open: reports, price checks and strategy notices.
export const triggerKinds = ["task", "alert", "strategy"];
export function triggers(events: WorkEvent[]) {
  return events.filter(
    (e) => triggerKinds.includes(e.kind) && (e.unread || e.detail.items || e.detail.price),
  );
}
