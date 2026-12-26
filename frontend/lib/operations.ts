import { research } from "./research";
export type LinkItem = { title: string; url: string; date: string };
type Detail = {
  items?: LinkItem[];
  price?: string;
  source?: string;
  newCount?: number;
  hit?: boolean;
  net?: string;
  quantity?: string;
  cash?: string;
  canEnter?: boolean;
  change?: string;
  opening?: string;
  last?: string;
  points?: [string, number][];
  changes?: { day: string; side: string; price: string }[];
  oid?: string | number;
  reason?: string;
  totalSz?: string;
  avgPx?: string;
};
export type Op = {
  id: string;
  kind: "task" | "alert" | "trade" | "strategy";
  testnet?: { quantity: string; due: string; net: string | null; busy: boolean } | null;
  state: string;
  revision: number;
  error?: string;
  due: string;
  updated: string;
  expires?: string;
  address?: string;
  source_id?: string;
  session_id?: string;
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
    price?: string;
    quantity?: string;
    notional?: string;
    action?: string;
    side?: string;
    tif?: string;
    oid?: string;
    reduceOnly?: boolean;
  };
  result: Detail;
  operation?: string;
};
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
  items: Op[];
  trades: Op[];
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
export function prepare(body: object) {
  return research<Op>("prepare", "POST", body);
}
export function command(op: Op, action: string) {
  return research<Op>("command", "POST", { id: op.id, revision: op.revision, action });
}
export function reviewLink(action?: Op): OpLink | undefined {
  if (action?.id)
    return { id: action.id, kind: action.kind, operation: action.operation, revision: action.revision };
}
