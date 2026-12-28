import { ticker } from "./market";
import { research, workspaceScope } from "./research";

type PublicResults<T> = {
  source: string;
  venue: "alpha-vantage" | "yahoo";
  fallbackReason?: string | null;
  results: T[];
};
export type Security = { symbol: string; name: string; type?: string };
export type Article = { title: string; url: string; publisher: string; published: string };
export type SymbolResults = PublicResults<Security>;
export type News = PublicResults<Article> & { symbol: string };

// The chart API reserves these exact tickers for USD crypto pairs (contracts.CRYPTO).
const coins = [
  ["BTC", "Bitcoin"], ["ETH", "Ethereum"], ["SOL", "Solana"],
  ["AVAX", "Avalanche"], ["HYPE", "Hyperliquid"],
] as const;

export function publicCoin(query: string) {
  const q = query.trim().toUpperCase();
  return coins.find(([code, name]) => q === code || q === code + "-USD" || q === name.toUpperCase());
}

export function cryptoTicker(symbol: string) {
  return coins.find(([code]) => symbol === code || symbol === code + "-USD");
}

export function watchKey(symbol: string) {
  return cryptoTicker(symbol)?.[0] ?? symbol;
}

export const SYMBOL_QUERY = /^[a-zA-Z0-9 .&'-]{1,40}$/;

// Bound both caches to the workspace. A failure must allow an immediate retry.
function recent<T>(load: (key: string) => Promise<T>) {
  let scope = workspaceScope();
  const entries = new Map<string, { at: number; read: Promise<T> }>();
  return (key: string) => {
    if (scope !== workspaceScope()) {
      scope = workspaceScope();
      entries.clear();
    }
    const at = Date.now();
    const hit = entries.get(key);
    if (hit && at - hit.at < 60000) return hit.read;
    const read = load(key);
    entries.delete(key);
    entries.set(key, { read, at });
    if (entries.size > 30) entries.delete(entries.keys().next().value!);
    read.catch(() => entries.get(key)?.read === read && entries.delete(key));
    return read;
  };
}

function validSource(data: PublicResults<unknown>) {
  return (data?.venue === "yahoo" || data?.venue === "alpha-vantage") &&
    typeof data.source === "string" && !!data.source.trim() && Array.isArray(data.results);
}

export const searchSymbols = recent(async (q): Promise<SymbolResults> => {
  if (!q.trim() || !SYMBOL_QUERY.test(q)) throw new Error("Invalid search");
  const data = await research<SymbolResults>("market/symbols?q=" + encodeURIComponent(q));
  if (!validSource(data)) throw new Error("Invalid symbols");
  const seen = new Set<string>();
  const results = data.results.flatMap((row) => {
    const symbol = typeof row?.symbol === "string" && ticker(row.symbol);
    if (!symbol || seen.has(symbol) || typeof row.name !== "string" || !row.name.trim()) return [];
    // Never display a namesake equity when the chart will resolve to a coin.
    if (cryptoTicker(symbol)) return [];
    seen.add(symbol);
    return [{ symbol, name: row.name.trim(), type: typeof row.type === "string" ? row.type : undefined }];
  });
  return { ...data, results };
});

function articleUrl(raw: string) {
  if (typeof raw !== "string" || !/^https?:\/\//i.test(raw) || /[\s\\]/.test(raw)) return;
  try {
    const url = new URL(raw);
    if (!url.username && !url.password && url.hostname.includes(".") &&
        !/^\d+\.\d+\.\d+\.\d+$/.test(url.hostname) && !url.hostname.endsWith(".localhost"))
      return url.href;
  } catch {}
}

export const marketNews = recent(async (symbol): Promise<News> => {
  if (ticker(symbol) !== symbol) throw new Error("Invalid news ticker");
  const data = await research<News>("market/news?symbol=" + encodeURIComponent(symbol));
  if (!validSource(data) || data.symbol !== symbol) throw new Error("Invalid news response");
  const seen = new Set<string>();
  const results = data.results.flatMap((row) => {
    const url = articleUrl(row?.url);
    if (!url || seen.has(url) || typeof row.title !== "string" || !row.title.trim() ||
        typeof row.publisher !== "string" || typeof row.published !== "string" ||
        !/(Z|[+-]\d\d:\d\d)$/.test(row.published) || !Number.isFinite(Date.parse(row.published))) return [];
    seen.add(url);
    return [{ ...row, url }];
  });
  return { ...data, results };
});
