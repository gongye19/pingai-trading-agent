import { sourceName, type PriceType, type PriceVenue } from "./sources";
import { research, workspaceScope } from "./research";

// Read-only charts from GET /api/v1/market/chart. Money stays a decimal string.
// Watchlist entries are public tickers or hl:<exact Hyperliquid Testnet coin>.
export const chartRanges = ["1D", "7D", "30D", "90D", "5Y"] as const;
export type ChartRange = (typeof chartRanges)[number];
export type Chart = {
  symbol: string;
  name: string;
  venue?: PriceVenue;
  priceType?: PriceType | null;
  fallbackReason?: string | null;
  market: "stocks" | "crypto" | "perp" | "spot";
  range: ChartRange;
  interval: string;
  currency: string;
  source: string;
  asOf: string;
  fetchedAt?: string | null;
  stale?: boolean;
  price: string;
  previousClose: string | null;
  change: string;
  changePct: number;
  open: string;
  high: string;
  low: string;
  points: { t: string; price: string; open?: string; high?: string; low?: string }[];
  dropped: number;
};

// A live Hyperliquid Testnet market from GET /api/v1/market/search.
export type Listing = {
  id: string;
  coin: string;
  name: string;
  kind: "perp" | "spot";
  dex: string;
  quote: string;
  maxLeverage: number | null;
  isolatedOnly: boolean;
};
export type MarketSearch = { query: string; source: string; markets: Listing[]; more: number };

export const WATCH_LIMIT = 12;
const TICKER = /^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$/;
const TESTNET = /^hl:[A-Za-z0-9@][A-Za-z0-9:/._-]{0,39}$/;
export const SEARCH_TEXT = /^[A-Za-z0-9 .:/@_-]{1,40}$/;

// In-flight reads and short-lived quotes must not follow an identity switch.
type Quote = { chart: Chart; until: number };
function marketReads() {
  return {
    scope: workspaceScope(),
    pending: new Map<string, Promise<Chart>>(),
    quotes: new Map<string, Quote>(),
    found: new Map<string, { at: number; result: Promise<MarketSearch> }>(),
  };
}
let reads = marketReads();
function currentReads() {
  if (reads.scope !== workspaceScope()) reads = marketReads();
  return reads;
}

export function marketChart(symbol: string, range: ChartRange = "1D") {
  const path = "market/chart?symbol=" + encodeURIComponent(symbol) + "&range=" + range;
  const { pending } = currentReads();
  const active = pending.get(path);
  if (active) return active;
  const request = research<Chart>(path).finally(() => pending.delete(path));
  pending.set(path, request);
  return request;
}

// Only the Overview reuses successful responses, and only until their next refresh.
export const quoteInterval = (range: ChartRange) => range === "1D" ? 60000 : 300000;

export function cachedQuote(symbol: string, range: ChartRange) {
  const hit = currentReads().quotes.get(symbol + "|" + range);
  return hit && hit.until > Date.now() ? hit.chart : undefined;
}

export async function overviewQuote(symbol: string, range: ChartRange): Promise<Quote> {
  const { quotes } = currentReads();
  const key = symbol + "|" + range;
  const hit = quotes.get(key);
  if (hit && hit.until > Date.now()) return hit;
  const chart = await marketChart(symbol, range);
  if (chart.symbol !== symbol || chart.range !== range ||
      (chart.venue && testnet(symbol) !== (chart.venue === "hyperliquid-testnet")))
    throw new Error("Mismatched chart");
  // The server is refreshing a stale copy. Check once early, then back off as usual.
  const delay = chart.stale && !hit?.chart.stale ? 10000 : quoteInterval(range);
  const quote = { chart, until: Date.now() + delay };
  quotes.delete(key);
  quotes.set(key, quote);
  if (quotes.size > WATCH_LIMIT * chartRanges.length) quotes.delete(quotes.keys().next().value!);
  return quote;
}

// Recent searches answer again for a minute, so retyping does not ask the server.
export function searchMarkets(text: string, now = Date.now()) {
  const { found } = currentReads();
  const q = text.trim();
  const hit = found.get(q);
  if (hit && now - hit.at < 60000) return hit.result;
  const result = research<MarketSearch>("market/search?q=" + encodeURIComponent(q));
  found.delete(q);
  found.set(q, { at: now, result });
  result.catch(() => found.get(q)?.result === result && found.delete(q));
  if (found.size > 30) found.delete(found.keys().next().value!);
  return result;
}

export function ticker(raw: string) {
  const symbol = raw.trim().toUpperCase();
  return TICKER.test(symbol) ? symbol : null;
}

export const testnet = (entry: string) => entry.startsWith("hl:");

// The provider can change with the range. Never infer it from a plain ticker.
export function quoteProvider(symbol: string, chart?: Chart) {
  if (testnet(symbol) || chart?.venue === "hyperliquid-testnet") return "Hyperliquid Testnet";
  if (chart?.venue) return sourceName(chart.venue);
  return chart?.source?.trim() || undefined;
}

// The first Alpha Vantage API returned only completed daily and weekly closes.
export function chartPriceType(chart: Chart) {
  const provider = quoteProvider(chart.symbol, chart);
  if (provider === "Hyperliquid Testnet") return;
  if (provider === "Yahoo Finance") return "latest";
  if (provider !== "Alpha Vantage") return;
  if (chart.priceType === "latest")
    return chart.market === "crypto" ? "crypto-intraday" : undefined;
  if (chart.priceType === "close" || chart.priceType === "delayed") return chart.priceType;
  if (chart.range === "90D" || chart.range === "5Y") return "close";
}

const newYorkDay = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/New_York" });

// Alpha close timestamps mark session boundaries, not the actual time of the last trade.
export function chartAsOf(chart: Chart) {
  const { asOf } = chart;
  if (chartPriceType(chart) !== "close" || /^\d{4}-\d{2}-\d{2}$/.test(asOf)) return asOf;
  const end = Date.parse(asOf);
  if (!Number.isFinite(end)) return;
  // A crypto session ends at the next UTC midnight. Points themselves mark bar starts.
  if (chart.market === "crypto") return new Date(end - 1).toISOString().slice(0, 10);
  return newYorkDay.format(end);
}

// A saved entry: Testnet ids keep their exact case, tickers are upper-cased.
export function entry(raw: string) {
  const value = raw.trim();
  return testnet(value) ? (TESTNET.test(value) ? value : null) : ticker(value);
}

// How an entry reads on screen: the exact coin for Testnet, the ticker for public quotes.
export const entryLabel = (entry: string) => (testnet(entry) ? entry.slice(3) : entry);

// The asset an icon depicts: xyz:NVDA and PURR/USDC show NVDA and PURR.
export const entryAsset = (entry: string) =>
  testnet(entry) ? entry.slice(3).replace(/^[a-z0-9]+:|\/.*$/g, "") : entry;

// The person's own list, newest last, without duplicates or invalid entries.
export function watchlist(list: unknown): string[] {
  if (!Array.isArray(list)) return [];
  const out: string[] = [];
  for (const raw of list) {
    const symbol = typeof raw === "string" ? entry(raw) : null;
    if (symbol && !out.includes(symbol)) out.push(symbol);
  }
  return out.slice(0, WATCH_LIMIT);
}

// Resolve a pending quote check against the latest saved list, even across editor remounts.
export function watchChange(symbol: string, add: boolean) {
  return (current: string[]) =>
    add ? watchlist([...current, symbol]) : current.filter((s) => s !== symbol);
}

// Largest moves first. Ties keep the watchlist order.
export function movers(charts: Chart[], count = 3) {
  return [...charts]
    .sort((a, b) => Math.abs(b.changePct) - Math.abs(a.changePct))
    .slice(0, count);
}

export function percent(value: number) {
  return (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(value).toFixed(2) + "%";
}

export function usd(value: string | number, signed = false) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  const digits = Math.abs(n) >= 1000 ? 2 : Math.abs(n) >= 1 ? 2 : 4;
  const text =
    "$" + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: digits });
  return (n < 0 ? "−" : signed && n > 0 ? "+" : "") + text;
}

// USD as dollars; Testnet prices in their own collateral or quote token, e.g. 1.25 USDC.
export function money(value: string | number, currency = "USD", signed = false) {
  if (currency === "USD") return usd(value, signed);
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  const digits = Math.abs(n) >= 1 ? 2 : 6;
  const text = Math.abs(n).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: digits,
  });
  return (n < 0 ? "−" : signed && n > 0 ? "+" : "") + text + " " + currency;
}

// Completed bars use their trading calendar. Intraday points keep the viewer's time zone.
export function stamps(chart: Chart, locale: string) {
  const options: Intl.DateTimeFormatOptions =
    chart.range === "1D"
      ? { hour: "numeric", minute: "2-digit" }
      : chart.range === "7D"
        ? { month: "short", day: "numeric", hour: "numeric" }
        : chart.range === "5Y"
          ? { year: "numeric", month: "short" }
          : { month: "short", day: "numeric" };
  if (chartPriceType(chart) === "close")
    options.timeZone = chart.market === "crypto" ? "UTC" : "America/New_York";
  const format = new Intl.DateTimeFormat(locale, options);
  const day = options.timeZone === "America/New_York"
    ? new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }) : format;
  return chart.points.map(({ t }) => (t.length === 10 ? day : format).format(new Date(t)));
}

// Saved lists, including empty lists, take precedence. Only symbols are seeded.
const defaultSymbols = ["BTC", "ETH", "SOL", "AVAX", "NVDA", "AAPL", "MSFT", "GOOGL", "SPY", "QQQ"];

export function shownWatchlist(saved: unknown, own: (string | undefined)[], loading = false) {
  if (saved !== undefined) return watchlist(saved);
  if (loading) return [];
  return watchlist([...own, ...defaultSymbols]);
}

// A strategy's forward net P&L over the last `days`, oldest first.
export function recentNet(points: [string, number][] | undefined, now: number, days = 30) {
  const start = now - days * 86400000;
  return (points ?? []).filter(([t, v]) => Date.parse(t) >= start && Number.isFinite(v)).map(([, v]) => v);
}
