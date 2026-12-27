import { research } from "./research";

// Read-only Yahoo Finance charts from GET /api/v1/market/chart. Money stays a decimal string.
export const chartRanges = ["1D", "7D", "30D", "90D", "5Y"] as const;
export type ChartRange = (typeof chartRanges)[number];
export type Chart = {
  symbol: string;
  name: string;
  market: "stocks" | "crypto";
  range: ChartRange;
  interval: string;
  currency: "USD";
  source: string;
  asOf: string;
  price: string;
  previousClose: string | null;
  change: string;
  changePct: number;
  open: string;
  high: string;
  low: string;
  points: { t: string; price: string }[];
  dropped: number;
};

export const WATCH_LIMIT = 12;
const TICKER = /^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$/;

// Both Overview panels ask for the same public 1D series. Share only the
// in-flight request, so retries and refreshes always fetch a fresh response.
const pending = new Map<string, Promise<Chart>>();

export function marketChart(symbol: string, range: ChartRange = "1D") {
  const path = "market/chart?symbol=" + encodeURIComponent(symbol) + "&range=" + range;
  const active = pending.get(path);
  if (active) return active;
  const request = research<Chart>(path).finally(() => pending.delete(path));
  pending.set(path, request);
  return request;
}

export function ticker(raw: string) {
  const symbol = raw.trim().toUpperCase();
  return TICKER.test(symbol) ? symbol : null;
}

// The person's own list, newest last, without duplicates or invalid tickers.
export function watchlist(list: unknown): string[] {
  if (!Array.isArray(list)) return [];
  const out: string[] = [];
  for (const raw of list) {
    const symbol = typeof raw === "string" ? ticker(raw) : null;
    if (symbol && !out.includes(symbol)) out.push(symbol);
  }
  return out.slice(0, WATCH_LIMIT);
}

export function toggleWatch(list: string[], symbol: string) {
  return list.includes(symbol)
    ? list.filter((s) => s !== symbol)
    : watchlist([...list, symbol]);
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

// Axis and cursor labels in the viewer's time zone, sized to the range.
export function stamps(chart: Chart, locale: string) {
  const options: Intl.DateTimeFormatOptions =
    chart.range === "1D"
      ? { hour: "numeric", minute: "2-digit" }
      : chart.range === "7D"
        ? { month: "short", day: "numeric", hour: "numeric" }
        : chart.range === "5Y"
          ? { year: "numeric", month: "short" }
          : { month: "short", day: "numeric" };
  const format = new Intl.DateTimeFormat(locale, options);
  return chart.points.map((p) => format.format(new Date(p.t)));
}

// Start with public quotes when no instruments are available. Explicit removals win.
export function shownWatchlist(saved: unknown, own: (string | undefined)[], loading = false) {
  if (saved !== undefined) return watchlist(saved);
  if (loading) return [];
  const symbols = watchlist(own);
  return symbols.length ? symbols : ["BTC", "ETH", "NVDA", "GOOGL", "SPY"];
}

// A strategy's forward net P&L over the last `days`, oldest first.
export function recentNet(points: [string, number][] | undefined, now: number, days = 30) {
  const start = now - days * 86400000;
  return (points ?? []).filter(([t, v]) => Date.parse(t) >= start && Number.isFinite(v)).map(([, v]) => v);
}
