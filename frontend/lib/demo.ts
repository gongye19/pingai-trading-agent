import type { Candle, Fill } from "./candles";
// Local fixtures only. No exchange, model or market connection.
const cryptoAssets = {
  BTC: { name: "Bitcoin", price: 97428.5, move: 2.34 },
  ETH: { name: "Ethereum", price: 3421.86, move: 1.68 },
  SOL: { name: "Solana", price: 186.24, move: -1.12 },
  HYPE: { name: "Hyperliquid", price: 26.83, move: 3.46 },
  AVAX: { name: "Avalanche", price: 38.64, move: -0.87 },
};
const equities = {
  NVDA: { name: "NVIDIA", price: 184.62, move: 2.84 },
  AAPL: { name: "Apple", price: 258.31, move: 1.05 },
  MSFT: { name: "Microsoft", price: 485.26, move: -0.73 },
  TSLA: { name: "Tesla", price: 412.38, move: 3.16 },
  AMZN: { name: "Amazon", price: 225.8, move: 0.87 },
  GOOGL: { name: "Alphabet", price: 286.32, move: 1.28 },
  META: { name: "Meta", price: 637.44, move: -1.09 },
};
export const assets = { ...cryptoAssets, ...equities };
type Known = keyof typeof assets;
// Fixture names keep autocomplete; server plans may carry any ticker or Hyperliquid coin.
export type Asset = Known | (string & {});
export const known = (symbol: Asset): symbol is Known => Object.hasOwn(assets, symbol);
// Unknown tickers have no fixture price; views show the ticker as the name.
export const info = (symbol: Asset) => (known(symbol) ? assets[symbol] : { name: symbol, price: NaN, move: 0 });
// Hyperliquid coins (ETH, xyz:NVDA) can paper-trade on Testnet; other tickers replay locally.
export const onTestnet = (symbol: Asset, source?: string) =>
  source === "hyperliquid" || Object.hasOwn(cryptoAssets, symbol) || symbol.includes(":");
export type Market = "stocks" | "crypto";
export const markets = {
  stocks: {
    initial: "NVDA",
    storage: "pingai-demo-stocks-1",
    zone: "New York",
  },
  crypto: {
    initial: "ETH",
    storage: "pingai-demo-1",
    zone: "Hong Kong",
  },
} as const;
export function isStock(symbol: Asset) {
  return Object.hasOwn(equities, symbol) || !onTestnet(symbol);
}
export const marketOf = (asset: Asset): Market => (isStock(asset) ? "stocks" : "crypto");
export const instrument = (asset: Asset) => (isStock(asset) ? asset + " · US" : asset + "-PERP");
const symbolsFor = (market: Market) => symbols.filter((symbol) => marketOf(symbol) === market);
// Old links carried a market prefix. Both markets now share one route.
export function parseRoute(hash: string) {
  return hash.replace(/^#/, "").replace(/^(?:crypto|stocks)\//, "") || "overview";
}

export const symbols = Object.keys(assets) as Asset[];
export type Rule = {
  symbol: Asset;
  direction: "drops" | "rises";
  pct: number;
  amount: number;
  name: string;
  today?: boolean;
};
export type Strategy = Rule & {
  id: string;
  version: number;
  active: boolean;
  pnl: number | null;
  realized: number;
  costs: number;
  seed: number;
};
export type Signal = Pick<Rule, "symbol" | "direction" | "pct"> & {
  id: string;
  active: boolean;
  createdAt?: number;
};
export type Item = {
  signalRef?: string;
  actor?: "user" | "ai" | "system";
  area?: string;
  seen?: boolean;
  // Built-in fixture. User actions never create one.
  sample?: boolean;
  market?: Market;
  id: string;
  title: string;
  kind: "trade" | "signal" | "update" | "note" | "pause";
  time: string;
  detail: string;
  strategy?: string;
};
export type Note = {
  id: string;
  text: string;
  date: string;
  title?: string;
  memory?: string;
  links?: string[];
  url?: string;
  kind?: "clip" | "file" | "link";
  file?: { name: string; size: number; type: string };
  excerpt?: string;
};
export type Data = {
  strategies: Strategy[];
  signals: Signal[];
  notes: Note[];
  events: Item[];
  watch: Asset[];
};
export const cryptoExample: Data = {
  strategies: [
    {
      id: "eth",
      name: "ETH Dip Buyer",
      symbol: "ETH",
      direction: "drops",
      pct: 3,
      amount: 100,
      active: true,
      pnl: 1248.6,
      realized: 946,
      costs: 14.52,
      version: 3,
      seed: 3,
    },
    {
      id: "btc",
      name: "BTC Momentum",
      symbol: "BTC",
      direction: "rises",
      pct: 2,
      amount: 250,
      active: true,
      pnl: 864.28,
      realized: 726,
      costs: 12.8,
      version: 2,
      seed: 8,
    },
    {
      id: "sol",
      name: "SOL Breakout",
      symbol: "SOL",
      direction: "rises",
      pct: 4,
      amount: 75,
      active: true,
      pnl: 489.76,
      realized: 325,
      costs: 8.2,
      version: 1,
      seed: 13,
    },
    {
      id: "hype",
      name: "HYPE Reversal",
      symbol: "HYPE",
      direction: "drops",
      pct: 5,
      amount: 50,
      active: false,
      pnl: -116.32,
      realized: -111.84,
      costs: 4.48,
      version: 2,
      seed: 26,
    },
  ],
  signals: [
    { symbol: "BTC", id: "b", direction: "rises", pct: 2, active: true },
    { symbol: "ETH", id: "e", direction: "drops", pct: 3, active: true },
    { symbol: "SOL", id: "s", direction: "rises", pct: 4, active: true },
  ],
  notes: [
    {
      id: "n",
      title: "ETH weekend liquidity",
      text: "Compare ETH dip entries on weekdays with weekend entries. Does lower liquidity change the outcome?",
      date: "Dec 23",
    },
  ],
  watch: ["BTC", "ETH", "SOL", "HYPE"],
  events: [
    {
      id: "1",
      kind: "trade",
      title: "ETH buy filled",
      strategy: "eth",
      time: "2m ago",
      sample: true,
      detail:
        "Demo fill · ETH Dip Buyer v3. The hourly close was 3.12% below the day open. A simulated $100 buy filled at $3,258.40. No exchange order was sent.",
    },
    {
      id: "2",
      kind: "signal",
      title: "BTC signal triggered",
      strategy: "btc",
      time: "18m ago",
      sample: true,
      detail:
        "BTC crossed +2% from the day open in the example feed. The strategy had already used its one entry for the day, so no new order was created.",
    },
    {
      id: "3",
      kind: "update",
      title: "Strategy updated",
      strategy: "sol",
      time: "1h ago",
      sample: true,
      detail:
        "SOL Breakout v1 was activated in the demo. It watches for an hourly close at least 4% above the day open.",
    },
    {
      id: "4",
      kind: "pause",
      title: "Strategy paused",
      strategy: "hype",
      time: "3h ago",
      sample: true,
      detail: "New entries for HYPE Reversal were paused. Previous results are preserved.",
    },
    {
      id: "5",
      kind: "trade",
      title: "BTC buy filled",
      strategy: "btc",
      time: "5h ago",
      sample: true,
      detail:
        "Demo fill · BTC Momentum v2. A simulated $250 buy filled after BTC closed 2.08% above the day open.",
    },
  ],
};
export const money = (n: number, signed = false) =>
  (n < 0 ? "−" : signed && n > 0 ? "+" : "") +
  "$" +
  Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const label = (s: Pick<Rule, "symbol" | "direction" | "pct">) =>
  s.symbol + " " + s.direction + " " + s.pct + "%";
export const id = () => crypto.randomUUID();
export const now = () =>
  new Date().toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Hong_Kong",
  }) + " HKT";
export function makeRule(
  symbol: Asset = "ETH",
  direction: Rule["direction"] = "drops",
  pct = 3,
  amount = 100,
): Rule {
  return {
    symbol,
    direction,
    pct,
    amount,
    name: symbol + (direction === "drops" ? " Dip Buyer" : " Breakout"),
  };
}
export function mentionedAssets(text: string) {
  const aliases: Partial<Record<Asset, string>> = {
    NVDA: "英伟达|輝達",
    AAPL: "苹果|蘋果",
    MSFT: "微软|微軟",
    TSLA: "特斯拉",
    AMZN: "亚马逊|亞馬遜",
    GOOGL: "谷歌|Google",
    META: "脸书",
    BTC: "比特币|比特幣",
    ETH: "以太坊",
  };
  return symbols.filter((s) =>
    new RegExp(
      "\\b(?:" + s + "|" + info(s).name + ")\\b" + (aliases[s] ? "|" + aliases[s] : ""),
      "i",
    ).test(text),
  );
}

export function interpret(text: string) {
  const matches = mentionedAssets(text);
  const asset = matches.length === 1 ? matches[0] : undefined;
  const percentages = Array.from(text.matchAll(/([\d.,]+)\s*[%％]/g));
  const amounts = Array.from(
    text.matchAll(/(?:\$|\bUSDC?\s*)([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:美元|USDC?\b)/gi),
  );
  const pct = percentages.length === 1 ? percentages[0][1] : undefined;
  const raw = amounts.length === 1 ? (amounts[0][1] ?? amounts[0][2]) : "";
  const amount = /^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$/.test(raw)
    ? Number(raw.replaceAll(",", ""))
    : 0;
  const down = /drop|fall|dip|declin|跌|回撤/i.test(text);
  const up = /rise|gain|jump|涨|突破/i.test(text);
  const trade = /\bbuy\b|买入|买|加仓/i.test(text);
  const ambiguous =
    /sell|short|卖|做空|不要|不买|别买|don[’']t|do not|never|not buy|stop|pause|取消|暂停/i.test(text);
  const rule =
    asset &&
    pct &&
    /^\d+(?:\.\d{1,2})?$/.test(pct) &&
    trade &&
    !ambiguous &&
    down !== up &&
    +pct > 0 &&
    +pct < 100 &&
    amount >= 1 &&
    amount <= 10000
      ? {
          ...makeRule(asset, down ? "drops" : "rises", +pct, amount),
          today: /today|今天|今日/i.test(text),
        }
      : null;
  return { asset, rule };
}
function noise(i: number, seed: number) {
  const v = Math.sin(i * 127.1 + seed * 311.7) * 43758.5453;
  return v - Math.floor(v);
}
export const ranges = ["1D", "7D", "30D", "90D", "All"] as const;
export type Period = (typeof ranges)[number];
export const days: Record<Period, number> = { "1D": 1, "7D": 7, "30D": 30, "90D": 90, All: 180 };
export function series(end: number, period: Period, seed = 0, count = 190) {
  const main = [
    0, 0.06, 0.03, 0.11, 0.09, 0.21, 0.25, 0.19, 0.16, 0.23, 0.29, 0.26, 0.37, 0.34, 0.42, 0.53, 0.5,
    0.55, 0.46, 0.37, 0.42, 0.39, 0.49, 0.6, 0.59, 0.65, 0.66, 0.76, 0.83, 0.77, 0.79, 0.73, 0.8, 0.76,
    0.84, 0.95, 0.91, 0.94, 1,
  ];
  const gap = end * [0.07, 0.21, 0.63, 0.89, 1][ranges.indexOf(period)];
  return Array.from({ length: count }, (_, i) => {
    const t = i / (count - 1);
    if (i === count - 1) return end;
    const idx = t * (main.length - 1),
      a = Math.floor(idx);
    const shape = main[a] + (main[a + 1] - main[a]) * (idx - a);
    const wiggle = (noise(i, seed) - 0.5) * 0.061 + (noise(Math.floor(i / 2), seed + 8) - 0.5) * 0.043;
    const skew = seed + ranges.indexOf(period) - 2;
    const shift = skew ? Math.sin(6 * t + skew) * 0.12 + Math.sin(21 * t + skew * 2) * 0.11 : 0;
    return end + gap * (shape - 1 + (i ? wiggle + shift * Math.sin(t * Math.PI) : 0));
  });
}

// Synthetic hourly closes. Reset the entry limit at each simulated day open.
// Chart points represent end-of-day P&L, not the number of evaluations.
export function replay(rule: Rule) {
  const seed = symbols.indexOf(rule.symbol) + 1;
  // One synthetic session per sample day, without a holiday calendar.
  const steps = isStock(rule.symbol) ? 6 : 24;
  let cost = 0,
    qty = 0,
    fills = 0,
    price = 100;
  const points = [0];
  const candles: Candle[] = [];
  for (let day = 1; day <= 30; day++) {
    const open = price;
    const dailyMove = (noise(day, seed) - 0.48) * 10;
    const trades: Fill[] = [];
    let high = open,
      low = open;
    for (let hour = 1; hour <= steps; hour++) {
      const t = hour / steps;
      const intraday = (noise(day * 24 + hour, seed) - 0.5) * 3 * Math.sin(Math.PI * t);
      const move = dailyMove * t + intraday;
      price = open * (1 + move / 100);
      high = Math.max(high, price);
      low = Math.min(low, price);
      const hit = rule.direction === "drops" ? move <= -rule.pct : move >= rule.pct;
      if (hit && !trades.length) {
        qty += rule.amount / price;
        cost += rule.amount;
        fills++;
        trades.push({
          side: "buy",
          price,
          quantity: rule.amount / price,
          amount: rule.amount,
          entryDay: day,
          hour,
        });
      }
    }
    candles.push({ day, open, high, low, close: price, trades });
    points.push(qty * price - cost);
  }
  return { points, cost, fills, net: points[30], candles };
}

export function homeData<J extends { market?: Market; active: boolean }>(
  data: Data & { jobs: J[] },
  selected: Market[],
) {
  const includes = (symbol: Asset) => selected.includes(marketOf(symbol));
  return {
    strategies: data.strategies.filter((s) => includes(s.symbol)),
    signals: data.signals.filter((s) => includes(s.symbol)),
    watch: data.watch.filter(includes),
    jobs: data.jobs.filter((j) => j.market && selected.includes(j.market)),
    events: data.events.filter((e) => e.market && selected.includes(e.market)),
  };
}

// Answer only comparisons supported by the visible demo snapshot.
export function marketQuestion(question: string, selected: Market[]): Asset[] {
  if (!question) return [];
  const scope = selected.flatMap(symbolsFor);
  const mentioned = mentionedAssets(question);
  if (!scope.length) return [];
  if (mentioned.length) return mentioned.filter((s) => scope.includes(s)).slice(0, 3);
  const sorted = scope.sort((a, b) => info(b).move - info(a).move);
  if (/跌幅|跌得|下跌|落后|最弱|跌最多|loser|fell|fall|down|worst|drop/i.test(question))
    return sorted.slice(-1);
  if (
    /涨幅|涨得|涨最多|上涨|领涨|最强|gainer|rose|rising|best|lead|top|highest|up the most/i.test(
      question,
    )
  )
    return sorted.slice(0, 1);
  if (/行情|表现|涨跌|市场|更新|market|update|mover|perform/i.test(question))
    return [sorted[0], sorted[sorted.length - 1]];
  return [];
}

// One deterministic sample history per instrument. Each chart is a suffix of that history,
// with its final session anchored to the displayed opening move and last quote.
export function quoteHistory(symbol: Asset, period: Period) {
  const { price, move } = info(symbol);
  const seed = symbols.indexOf(symbol) + 1;
  const open = price / (1 + move / 100);
  const count = days[period];
  const prices = [open];
  for (let i = 1; i < count; i++) {
    const change = (noise(i, seed * 7) - 0.49) * 0.055;
    prices.push(prices[i - 1] * Math.exp(-change));
  }
  prices.reverse();
  prices.push(price);
  const steps = 144;
  const stride = count === 1 ? 1 : count <= 7 ? 6 : count <= 30 ? 24 : count <= 90 ? 72 : 144;
  const points: number[] = [];
  for (let i = 0; i < count; i++) {
    const start = prices[i],
      end = prices[i + 1];
    // Use the same intraday path at every resolution and preserve the daily closes.
    let walk = 0;
    const path = Array.from({ length: steps }, (_, j) => {
      const sample = noise((count - i) * 200 + j, seed * 11);
      walk += ((sample - 0.5) * 0.05) / Math.sqrt(steps);
      return walk;
    });
    points.push(start);
    for (let j = stride; j < steps; j += stride) {
      const t = j / steps;
      points.push((start + (end - start) * t) * Math.exp(path[j - 1] - t * walk));
    }
  }
  points.push(price);
  return points;
}
