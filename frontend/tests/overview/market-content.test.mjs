import assert from "node:assert/strict";
import { test } from "node:test";
import { register } from "node:module";
register(
  "data:text/javascript," + encodeURIComponent(
    'export function resolve(s,c,next){return next(s.startsWith(".")&&!s.endsWith(".ts")?s+".ts":s,c)}',
  ), import.meta.url,
);
const { publicCoin, watchKey, marketNews, searchSymbols } = await import("../../lib/api/market-content.ts");
const { setWorkspace } = await import("../../lib/api/research.ts");
const meta = { venue: "alpha-vantage", source: "Alpha Vantage" };
const article = { title: "Example", url: "https://example.test/story", publisher: "Example",
  published: "2026-12-28T10:05:00+00:00" };

test("coin aliases keep their USD chart, separate from Testnet and namesake funds", async (t) => {
  for (const [code, name] of [["ETH", "Ethereum"], ["BTC", "Bitcoin"], ["SOL", "Solana"],
    ["AVAX", "Avalanche"], ["HYPE", "Hyperliquid"]]) {
    assert.deepEqual(publicCoin(name.toLowerCase()), [code, name]);
    assert.deepEqual(publicCoin(code), [code, name]);
    assert.equal(watchKey(code + "-USD"), code);
    assert.notEqual(watchKey("hl:" + code), code);
  }
  t.mock.method(globalThis, "fetch", async () => Response.json({ ...meta, results: [
    { symbol: "BTC", name: "Ticker collision" }, { symbol: "ETH-USD", name: "Duplicate" },
    { symbol: "IBIT", name: "Bitcoin ETF" }, { symbol: "ibit", name: "Duplicate" },
    { symbol: "hl:BTC", name: "Testnet" }, null,
  ] }));
  assert.deepEqual((await searchSymbols("Bitcoin")).results.map(r => r.symbol), ["IBIT"]);
});

test("news validates the selected ticker, publication zone and external original", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async url => {
    calls.push(url);
    if (calls.length === 1) return Response.json({ ...meta, symbol: "AMD", results: [article] });
    if (calls.length === 2) return Response.json({}, { status: 503 });
    const bad = ["javascript:alert(1)", "file:///tmp/news", "//example.test", "https://user@example.test",
      "http://example.invalid/news", "https://127.0.0.1/story", "https://localhost", "https://example.test/\nbad"];
    return Response.json({ symbol: "NVDA", venue: "yahoo", source: "Yahoo Finance", fallbackReason: "limit",
      results: [null, ...bad.map(url => ({ ...article, url })),
        { ...article, published: "2026-01-01T00:00:00" }, article, article] });
  });
  await assert.rejects(marketNews("hl:NVDA"));
  await assert.rejects(searchSymbols("hl:BTC"));
  assert.deepEqual(calls, []);
  await assert.rejects(marketNews("NVDA"), /Invalid news/);
  await assert.rejects(marketNews("NVDA"), /503/);
  const data = await marketNews("NVDA");
  assert.deepEqual(data.results, [article]);
  assert.equal(data.fallbackReason, "limit");
  assert.equal(data.source, "Yahoo Finance");
  assert.deepEqual(calls, Array(3).fill("/api/v1/market/news?symbol=NVDA"));
});

test("reads share in-flight and empty results, expire and never leak across workspaces", async (t) => {
  let now = 100;
  t.mock.method(Date, "now", () => now);
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push([url, init.headers["X-Workspace-Id"]]);
    return Response.json({ ...meta, symbol: "AAPL", results: [] });
  });
  setWorkspace("one");
  for (const [fn, key] of [[marketNews, "AAPL"], [searchSymbols, "Apple"]]) {
    const a = fn(key);
    assert.equal(fn(key), a);
    assert.deepEqual((await a).results, []);
    assert.equal(fn(key), a);
  }
  now += 60000;
  await marketNews("AAPL");
  setWorkspace("two");
  await marketNews("AAPL");
  await searchSymbols("Apple");
  assert.deepEqual(calls.map(c => c[1]), ["one", "one", "one", "two", "two"]);
  setWorkspace();
});
