import type { Asset } from "./demo";

// Read-only examples, independent of the strategy backtest and of any configured wallet.
// One opening order per lot in these fixtures. A real account needs a reconciled position snapshot.
export type Venue = "local" | "testnet" | "mainnet";
export type OrderState = "waiting" | "open" | "partial" | "filled" | "canceled" | "rejected";
export type Fill = { time: string; size: number; price: number; fee: number };
export type Order = {
  id: string;
  symbol: Asset;
  side: "buy" | "sell";
  time: string;
  size: number;
  price: number;
  state: OrderState;
  fills: Fill[];
  trigger?: string;
  closeOf?: string;
  strategy?: string;
};
export type Position = { entry: Order; exit?: Order; mark: number; leverage: number };
export type Account = {
  venue: Venue;
  currency: "USD" | "USDC";
  equity: number;
  available: number;
  margin: number;
  withdrawable?: number;
  history: number[];
  orders: Order[];
  positions: Position[];
  closed: Position[];
};
export const filledSize = (order: Order) => order.fills.reduce((sum, t) => sum + t.size, 0);
export function average(order: Order) {
  const size = filledSize(order);
  return size ? order.fills.reduce((sum, t) => sum + t.size * t.price, 0) / size : undefined;
}
export const pending = (o: Order) =>
  o.state === "waiting" || o.state === "open" || o.state === "partial";
export function pnl(p: Position) {
  const gross = (p.mark - average(p.entry)!) * filledSize(p.entry) * (p.entry.side === "buy" ? 1 : -1);
  const fee = p.exit ? [...p.entry.fills, ...p.exit.fills].reduce((a, b) => a + b.fee, 0) : 0;
  return gross - fee;
}
const fill = (time: string, size: number, price: number, fee: number): Fill => ({
  time,
  size,
  price,
  fee,
});
function order(
  id: string,
  symbol: Asset,
  side: Order["side"],
  time: string,
  size: number,
  price: number,
  state: OrderState,
  extra: Partial<Order> = {},
): Order {
  return {
    id,
    symbol,
    side,
    time,
    size,
    price,
    state,
    fills: state === "filled" ? [fill(time, size, price, 0)] : [],
    ...extra,
  };
}
const nvda = order("P-1045", "NVDA", "buy", "12/24 23:12", 40, 167.4, "filled", { strategy: "nvda" });
const apple = order("P-1042", "AAPL", "buy", "12/23 22:51", 24, 245.75, "filled", { strategy: "aapl" });
const msft = order("P-1044", "MSFT", "buy", "12/24 22:46", 8, 491.03, "filled", { strategy: "msft" });
const google = order("P-1038", "GOOGL", "buy", "12/21 23:33", 10, 270.8, "filled");
const exitGoogle = order("P-1046", "GOOGL", "sell", "12/25 00:53", 10, 284.05, "filled", {
  closeOf: google.id,
});
const tesla = order("P-1039", "TSLA", "buy", "12/22 22:36", 4, 418.2, "filled", { strategy: "tsla" });
const exitTesla = order("P-1041", "TSLA", "sell", "12/23 02:14", 4, 403.6, "filled", {
  closeOf: tesla.id,
  strategy: "tsla",
});
const eth = order("T-2088", "ETH", "buy", "12/26 11:36", 1.5, 3260, "partial", {
  fills: [fill("12/26 11:37", 0.6, 3259, 0.39), fill("12/26 11:38", 0.4, 3260, 0.26)],
});
const btc = order("T-2086", "BTC", "buy", "12/26 08:04", 0.03, 95120, "filled", {
  fills: [fill("12/26 08:04", 0.03, 95120, 0.57)],
});
const sol = order("T-2083", "SOL", "sell", "12/25 19:42", 8, 183.15, "filled", {
  fills: [fill("12/25 19:42", 8, 183.15, 0.29)],
});
const hype = order("T-2080", "HYPE", "buy", "12/24 18:05", 30, 25.38, "filled", {
  fills: [fill("12/24 18:05", 30, 25.38, 0.15)],
});
const exitHype = order("T-2087", "HYPE", "sell", "12/26 09:15", 30, 26.74, "filled", {
  closeOf: hype.id,
  fills: [fill("12/26 09:15", 30, 26.74, 0.16)],
});
const priorEth = order("T-2075", "ETH", "sell", "12/22 07:15", 0.5, 3248, "filled", {
  fills: [fill("12/22 07:15", 0.5, 3248, 0.32)],
});
const exitEth = order("T-2082", "ETH", "buy", "12/25 09:20", 0.5, 3290, "filled", {
  closeOf: priorEth.id,
  fills: [fill("12/25 09:20", 0.5, 3290, 0.33)],
});
export const accounts: Account[] = [
  {
    venue: "local",
    currency: "USD",
    equity: 25842.36,
    available: 7486.84,
    margin: 889.2,
    history: [
      24618.38, 24820, 24798, 24682, 24842, 25132, 25040, 25070, 25300, 25248, 25401, 25280, 25346,
      25401, 25356, 25442, 25682, 25582, 25787,
    ],
    positions: [
      { entry: nvda, mark: 184.62, leverage: 1 },
      { entry: apple, mark: 258.31, leverage: 1 },
      { entry: msft, mark: 485.26, leverage: 1 },
    ],
    closed: [
      { entry: google, exit: exitGoogle, mark: 284.05, leverage: 1 },
      { entry: tesla, exit: exitTesla, mark: 403.6, leverage: 1 },
    ],
    orders: [
      order("P-1049", "AAPL", "buy", "12/25 01:20", 2, 239.6, "open", { strategy: "aapl" }),
      order("P-1048", "GOOGL", "buy", "12/25 01:15", 2, 205, "open"),
      order("P-1047", "AMZN", "buy", "12/25 01:04", 10, 206, "canceled"),
      exitGoogle,
      nvda,
      msft,
      apple,
      exitTesla,
      tesla,
      google,
    ],
  },
  {
    venue: "testnet",
    currency: "USDC",
    equity: 6240.85,
    available: 3117.91,
    margin: 3122.94,
    withdrawable: 2998.31,
    history: [
      6013.45, 5988, 6055, 6038, 6041, 6108, 6071, 6134, 6201, 6172, 6124, 6118, 6065, 6092, 6151, 6134,
      6192, 6230, 6200,
    ],
    positions: [
      { entry: eth, mark: 3421.86, leverage: 3 },
      { entry: btc, mark: 97428.5, leverage: 3 },
      { entry: sol, mark: 186.24, leverage: 2 },
    ],
    closed: [
      { entry: hype, exit: exitHype, mark: 26.74, leverage: 2 },
      { entry: priorEth, exit: exitEth, mark: 3290, leverage: 3 },
    ],
    orders: [
      order("T-2091", "SOL", "buy", "12/26 13:08", 8, 197, "waiting", { trigger: "≥ 196.00" }),
      order("T-2090", "BTC", "buy", "12/26 12:50", 0.01, 92500, "open"),
      order("T-2089", "ETH", "buy", "12/26 12:08", 20, 3300, "rejected"),
      eth,
      exitHype,
      btc,
      order("T-2085", "HYPE", "buy", "12/25 22:17", 5, 24.5, "canceled"),
      sol,
      exitEth,
      hype,
      priorEth,
    ],
  },
];

// Local replay capital and explicitly simulated executions never enter the testnet fixture.
export function localAccount(strategies: import("./studio").Paper[], orders: Order[]): Account {
  const capital = strategies.reduce((sum, s) => sum + (s.trialId ? (s.capital ?? 0) : 0), 0);
  const positions = orders.map((entry) => ({ entry, mark: average(entry)!, leverage: 1 }));
  return {
    venue: "local",
    currency: "USD",
    equity: capital,
    margin: 0,
    available: capital - orders.reduce((sum, o) => sum + o.size * o.price, 0),
    positions,
    orders,
    closed: [],
    history: [],
  };
}
export function demoFill(s: import("./studio").Paper, price: number, time: string): Order {
  const size = s.amount / price;
  return order("P-" + s.id, s.symbol, "buy", time, size, price, "filled", {
    strategy: s.id,
    fills: [fill(time, size, price, 0)],
  });
}
