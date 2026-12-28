import assert from "node:assert/strict";
import { register } from "node:module";
import { test } from "node:test";
register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s, c, next) { return next(s.startsWith(".") && !s.endsWith(".ts") ? s + ".ts" : s, c); }',
    ),
  import.meta.url,
);
const m = await import("../../lib/api/market.ts");

const chart = (symbol, changePct, extra = {}) => ({
  symbol,
  name: symbol,
  market: "stocks",
  range: "1D",
  interval: "5m",
  currency: "USD",
  source: "Yahoo Finance",
  asOf: "2026-12-24T21:00:00Z",
  price: "100",
  previousClose: "99",
  change: "1",
  changePct,
  open: "99",
  high: "101",
  low: "98",
  points: [
    { t: "2026-12-24T14:30:00Z", price: "99.5" },
    { t: "2026-12-24T21:00:00Z", price: "100" },
  ],
  dropped: 0,
  ...extra,
});

test("the watchlist keeps valid, unique tickers in order and caps its size", () => {
  assert.deepEqual(m.watchlist([" nvda", "NVDA", "btc", "xyz:NVDA", "", 7, "^ndx", "brk-b"]), [
    "NVDA",
    "BTC",
    "^NDX",
    "BRK-B",
  ]);
  assert.deepEqual(m.watchlist("NVDA"), []);
  assert.equal(m.watchlist(Array.from({ length: 20 }, (_, i) => "T" + i)).length, m.WATCH_LIMIT);
  assert.deepEqual(m.watchChange("AAPL", true)(["NVDA"]), ["NVDA", "AAPL"]);
  assert.deepEqual(m.watchChange("NVDA", false)(["NVDA", "AAPL"]), ["AAPL"]);
  assert.equal(m.ticker("xyz:NVDA"), null);
});

test("own records fill the list only until the person saves one, even an empty one", () => {
  const own = ["ETH", undefined, "XBI", "eth", "xyz:NVDA"];
  const list = m.shownWatchlist(undefined, own);
  assert.deepEqual(list.slice(0, 3), ["ETH", "XBI", "BTC"]);
  assert.equal(list.length, new Set(list).size);
  assert.equal(m.shownWatchlist(undefined, ["XBI", "TSLA", "BABA"]).length, 12);
  assert.deepEqual(m.shownWatchlist([], own), []);
  assert.deepEqual(m.shownWatchlist(["NVDA"], own), ["NVDA"]);
});

test("an untouched empty workspace has quotes, while clearing or editing stays authoritative", () => {
  assert.deepEqual(m.shownWatchlist(undefined, [undefined, "xyz:NVDA"]), [
    "BTC", "ETH", "SOL", "AVAX", "NVDA", "AAPL", "MSFT", "GOOGL", "SPY", "QQQ",
  ]);
  assert.deepEqual(m.shownWatchlist(undefined, [], true), []);
  assert.deepEqual(m.shownWatchlist(["ETH"], [], true), ["ETH"]);
  assert.deepEqual(m.shownWatchlist([], [], true), []);
  assert.deepEqual(m.shownWatchlist([], []), []);
  assert.deepEqual(m.shownWatchlist(["MSFT"], []), ["MSFT"]);
});

test("moves rank by size in either direction and format without inventing values", () => {
  const ranked = m.movers([chart("A", 0.5), chart("B", -2.1), chart("C", 1.2), chart("D", 0.1)]);
  assert.deepEqual(
    ranked.map((c) => c.symbol),
    ["B", "C", "A"],
  );
  assert.equal(m.percent(2.84), "+2.84%");
  assert.equal(m.percent(-0.5), "−0.50%");
  assert.equal(m.percent(0), "0.00%");
  assert.equal(m.usd("184.6200"), "$184.62");
  assert.equal(m.usd("-5.1", true), "−$5.10");
  assert.equal(m.usd("5.1", true), "+$5.10");
  assert.equal(m.usd("0.012345"), "$0.0123");
  assert.equal(m.usd("not a number"), "—");
});

test("axis labels follow each point's own time", () => {
  const day = m.stamps(chart("A", 1), "en-US");
  assert.equal(day.length, 2);
  const five = m.stamps(chart("A", 1, { range: "5Y" }), "en-US");
  assert.match(five[0], /2026/);
});

test("the strategy trend is the forward ledger's last 30 days only", () => {
  const now = Date.parse("2026-12-27T00:00:00Z");
  const points = [
    ["2026-11-01T00:00:00Z", 1],
    ["2026-12-01T00:00:00Z", 2],
    ["2026-12-20T00:00:00Z", Number.NaN],
    ["2026-12-26T00:00:00Z", 3],
  ];
  assert.deepEqual(m.recentNet(points, now), [2, 3]);
  assert.deepEqual(m.recentNet(undefined, now), []);
});

test("two panels share a quote in flight, never a completed response or failed request", async (t) => {
  let calls = 0;
  t.mock.method(globalThis, "fetch", async () => {
    calls++;
    if (calls === 3) return new Response("{}", { status: 503 });
    return Response.json(chart("BTC", 1));
  });
  const first = m.marketChart("BTC");
  assert.equal(m.marketChart("BTC", "1D"), first);
  await Promise.all([first, m.marketChart("BTC", "7D")]);
  assert.equal(calls, 2);
  await assert.rejects(m.marketChart("BTC"), /503/);
  assert.equal((await m.marketChart("BTC")).symbol, "BTC");
  assert.equal(calls, 4);
});

test("Testnet entries keep their exact coin next to Yahoo tickers", () => {
  const list = ["hl:xyz:NVDA", "NVDA", "hl:BTC", "btc", "hl:kPEPE", "hl:KPEPE", "hl:@107"];
  assert.deepEqual(m.watchlist([...list, "hl:xyz:NVDA", "hl:a b", "hl:", "HL:BTC"]), [
    "hl:xyz:NVDA",
    "NVDA",
    "hl:BTC",
    "BTC",
    "hl:kPEPE",
    "hl:KPEPE",
    "hl:@107",
  ]);
  assert.deepEqual(m.watchChange("hl:xyz:NVDA", true)(["NVDA"]), ["NVDA", "hl:xyz:NVDA"]);
  assert.deepEqual(m.watchChange("hl:xyz:NVDA", false)(["NVDA", "hl:xyz:NVDA"]), ["NVDA"]);
  assert.deepEqual(m.shownWatchlist(["hl:PURR/USDC"], ["ETH"]), ["hl:PURR/USDC"]);
  assert.deepEqual(
    ["hl:xyz:NVDA", "hl:PURR/USDC", "hl:@107", "hl:kPEPE", "^NDX"].map((e) => [
      m.entryLabel(e),
      m.entryAsset(e),
    ]),
    [
      ["xyz:NVDA", "NVDA"],
      ["PURR/USDC", "PURR"],
      ["@107", "@107"],
      ["kPEPE", "kPEPE"],
      ["^NDX", "^NDX"],
    ],
  );
  assert.equal(m.money("184.62", "USD"), "$184.62");
  assert.equal(m.money("1.5", "USDC"), "1.50 USDC");
  assert.equal(m.money("-0.000123", "USDC", true), "−0.000123 USDC");
  assert.equal(m.money("2", "USDH", true), "+2.00 USDH");
  assert.equal(m.money("x", "USDC"), "—");
});

test("search reuses a recent answer for a minute and never keeps a failure", async (t) => {
  const asked = [];
  t.mock.method(globalThis, "fetch", async (url) => {
    asked.push(String(url));
    if (asked.length === 2) return new Response("{}", { status: 503 });
    return Response.json({ query: "x", source: "Hyperliquid Testnet", markets: [], more: 0 });
  });
  const now = 1_000_000;
  const first = m.searchMarkets(" xyz:NVDA ", now);
  assert.equal(m.searchMarkets("xyz:NVDA", now + 59000), first);
  await first;
  assert.equal(asked.length, 1);
  assert.match(asked[0], /market\/search\?q=xyz%3ANVDA$/);
  await assert.rejects(m.searchMarkets("xyz:NVDA", now + 60000), /503/);
  await m.searchMarkets("xyz:NVDA", now + 60001);
  assert.equal(asked.length, 3);
});

test("a delayed Yahoo addition respects intervening Testnet edits", () => {
  const add = m.watchChange("QQQ", true);
  const remaining = m.watchChange("hl:BTC", false)(["hl:ETH", "hl:BTC"]);
  assert.deepEqual(add(remaining), ["hl:ETH", "QQQ"]);
  assert.deepEqual(add(add(remaining)), ["hl:ETH", "QQQ"]);
  assert.deepEqual(add([]), ["QQQ"]);
});

test("Overview shares only fresh quotes within a workspace, including late arrivals", async (t) => {
  const { setWorkspace } = await import("../../lib/api/research.ts");
  let now = 12000;
  t.mock.method(Date, "now", () => now);
  let finish;
  const fetch = t.mock.method(globalThis, "fetch", async (url, init) => {
    const owner = init.headers["X-Workspace-Id"];
    if (owner === "first") await new Promise((resolve) => { finish = resolve; });
    return Response.json(chart("ETH", 1, { name: owner, range: String(url).endsWith("7D") ? "7D" : "1D" }));
  });
  setWorkspace("first");
  const late = m.overviewQuote("ETH", "1D");
  setWorkspace("second");
  const quote = await m.overviewQuote("ETH", "1D");
  finish();
  await late;
  assert.equal(quote.chart.name, "second");
  now += 59999;
  assert.equal(await m.overviewQuote("ETH", "1D"), quote);
  assert.equal(fetch.mock.callCount(), 2);
  now++;
  await m.overviewQuote("ETH", "1D");
  await m.overviewQuote("ETH", "7D");
  assert.equal(fetch.mock.callCount(), 4);
  setWorkspace();
});

test("stale Overview quotes keep source time and receive just one early recheck", async (t) => {
  let now = 100;
  t.mock.method(Date, "now", () => now);
  const stale = chart("AMD", 0, { stale: true, fetchedAt: "2026-12-24T21:03:00Z" });
  const fetch = t.mock.method(globalThis, "fetch", async () => Response.json(stale));
  const first = await m.overviewQuote("AMD", "1D");
  assert.deepEqual(first, { chart: stale, until: now + 10000 });
  now = first.until;
  const [a, b] = await Promise.all([m.overviewQuote("AMD", "1D"), m.overviewQuote("AMD", "1D")]);
  assert.equal(a.until, now + 60000);
  assert.deepEqual(a, b);
  assert.equal(fetch.mock.callCount(), 2);
});

test("sources follow the requested range and quote, not the ticker or a default provider", async () => {
  const { fallbackText } = await import("../../lib/api/sources.ts");
  const { dataName } = await import("../../lib/api/research.ts");
  const alpha = chart("NVDA", 2, { venue: "alpha-vantage", source: "Alpha Vantage", range: "90D" });
  assert.equal(m.quoteProvider("NVDA"), undefined);
  assert.equal(m.quoteProvider("NVDA", alpha), "Alpha Vantage");
  assert.equal(m.quoteProvider("NVDA", chart("NVDA", 1)), "Yahoo Finance");
  assert.equal(m.quoteProvider("hl:BTC"), "Hyperliquid Testnet");
  assert.equal(m.quoteProvider("hl:xyz:NVDA", { venue: "hyperliquid-testnet" }), "Hyperliquid Testnet");
  assert.equal(dataName({ source: "yahoo" }, { source: "Hyperliquid Testnet" }), "Hyperliquid Testnet");
  assert.equal(dataName({ source: "yahoo" }), "Yahoo Finance");
  assert.equal(dataName({}), "—");
  const codes = ["no_access", "limit", "unavailable", "out_of_date", "incomplete", "split", "unsupported_symbol", "no_data"];
  for (const tr of [(en) => en, (_, zh) => zh]) {
    assert.equal(new Set(codes.map((code) => fallbackText(code, tr))).size, codes.length);
    assert.doesNotMatch(fallbackText("raw upstream error", tr), /raw upstream error/);
  }
});

test("research sources retain distinct public read labels and omit private Testnet records", async () => {
  const { marketSources } = await import("../../lib/api/sources.ts");
  const labels = [
    "Alpha Vantage · TIME_SERIES_DAILY · completed daily bars",
    "Alpha Vantage · GLOBAL_QUOTE close 2026-12-24",
    "Yahoo Finance · 2026-12-24 21:00 UTC",
    "Hyperliquid Testnet · mid",
  ];
  assert.deepEqual(marketSources([...labels, ...labels, "Hyperliquid Testnet · fills",
    "Hyperliquid Testnet · account", "Yahoo Finance · https://example.invalid", null]), labels);
  assert.equal(marketSources(undefined), undefined);
});

test("intraday pricing and completed closes are distinct even for one provider", async () => {
  const { priceLabel, quoteTime, marketLabel } = await import("../../lib/api/sources.ts");
  const alpha = (extra) => chart("NVDA", 2, { venue: "alpha-vantage", source: "Alpha Vantage", ...extra });
  assert.equal(m.chartPriceType(alpha({ priceType: "delayed", stale: true })), "delayed");
  assert.equal(m.chartPriceType(alpha({ priceType: "latest", market: "crypto" })), "crypto-intraday");
  assert.equal(m.chartPriceType(alpha({ priceType: "close" })), "close");
  assert.equal(m.chartPriceType(alpha({ range: "90D", interval: "1d" })), "close");
  assert.equal(m.chartPriceType(alpha({ range: "5Y", interval: "1wk" })), "close");
  assert.equal(m.chartPriceType(alpha({})), undefined);
  assert.equal(m.chartPriceType(chart("BTC", 1, { fallbackReason: "split" })), "latest");
  assert.equal(m.chartPriceType(chart("hl:BTC", 1, { venue: "hyperliquid-testnet", priceType: "latest" })), undefined);
  for (const tr of [en => en, (_, zh) => zh]) {
    assert.match(marketLabel("Alpha Vantage · GLOBAL_QUOTE delayed 15 min 2026-12-24", tr), /15 .*2026-12-24$/);
    assert.match(marketLabel("Alpha Vantage · TIME_SERIES_DAILY_ADJUSTED · split-adjusted completed daily bars", tr), /split-adjusted|仅调整拆股/);
    assert.match(priceLabel("delayed", tr), /15/);
    assert.match(priceLabel("crypto-intraday", tr), /Crypto|加密/);
    assert.match(priceLabel("close", tr), /Closing|收盘/);
    assert.equal(quoteTime("2026-12-24", tr), "2026-12-24");
    assert.equal(quoteTime("2026-12-24T15:45:00-05:00", tr), quoteTime("2026-12-24T20:45:00Z", tr));
    assert.equal(quoteTime("bad", tr), "—");
  }
});

test("Alpha closes show only the trading day, including early closes and UTC crypto boundaries", () => {
  const daily = chart("NVDA", 1, { venue: "alpha-vantage", source: "Alpha Vantage",
    range: "90D", interval: "1d", priceType: "close" });
  assert.equal(m.chartAsOf(daily), "2026-12-24");
  assert.equal(m.chartAsOf({ ...daily, range: "5Y", interval: "1wk", priceType: undefined }), "2026-12-24");
  assert.equal(m.chartAsOf({ ...daily, asOf: "2026-07-02T03:45:00Z" }), "2026-07-01");
  const crypto = { ...daily, market: "crypto", symbol: "BTC", asOf: "2027-01-01T00:00:00Z" };
  assert.equal(m.chartAsOf(crypto), "2026-12-31");
  assert.equal(m.chartAsOf({ ...crypto, asOf: "2026-12-31" }), "2026-12-31");
  assert.equal(m.chartAsOf({ ...crypto, priceType: "latest", range: "1D" }), crypto.asOf);
  assert.equal(m.chartAsOf({ ...daily, priceType: "delayed", range: "7D" }), daily.asOf);
  assert.equal(m.chartAsOf({ ...daily, venue: "yahoo" }), daily.asOf);
  assert.equal(m.chartAsOf({ ...daily, venue: "hyperliquid-testnet" }), daily.asOf);
  assert.deepEqual(m.stamps(daily, "en-US"), ["Dec 24", "Dec 24"]);
  const points = [{ t: "2026-12-24" }, { t: "2026-12-25T02:00:00Z" }];
  assert.deepEqual(m.stamps({ ...daily, points }, "en-US"), ["Dec 24", "Dec 24"]);
});

test("intent reads populate only the exact chart and workspace, without duplicate fetches", async (t) => {
  const { setWorkspace } = await import("../../lib/api/research.ts");
  setWorkspace("picker");
  const fetch = t.mock.method(globalThis, "fetch", async () => Response.json(chart("NVDA", 1, { range: "90D" })));
  const warm = m.overviewQuote("NVDA", "90D");
  const selected = m.overviewQuote("NVDA", "90D");
  assert.equal(m.cachedQuote("NVDA", "90D"), undefined);
  await warm;
  assert.equal(m.cachedQuote("NVDA", "90D").price, (await selected).chart.price);
  assert.equal(fetch.mock.callCount(), 1);
  for (const [symbol, period] of [["NVDA", "1D"], ["AAPL", "90D"], ["hl:NVDA", "90D"]]) {
    await assert.rejects(m.overviewQuote(symbol, period), /Mismatched/);
    assert.equal(m.cachedQuote(symbol, period), undefined);
  }
  setWorkspace("next");
  assert.equal(m.cachedQuote("NVDA", "90D"), undefined);
  setWorkspace();
});
