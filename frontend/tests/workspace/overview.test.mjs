import { test } from "node:test";
import assert from "node:assert/strict";
import { marketQuestion } from "../../lib/local/demo.ts";
import { preferences, connectionSettings, emptyConnections } from "../../lib/workspace/preferences.ts";

test("market questions compare visible symbols and respect the home market scope", () => {
  assert.deepEqual(marketQuestion("Which asset rose most?", ["stocks"]), ["TSLA"]);
  assert.deepEqual(marketQuestion("谁的跌幅最大？", ["crypto"]), ["SOL"]);
  assert.deepEqual(marketQuestion("对比苹果和英伟达", ["stocks"]), ["NVDA", "AAPL"]);
  assert.deepEqual(marketQuestion("Compare BTC and NVDA", ["crypto", "stocks"]), ["BTC", "NVDA"]);
  assert.deepEqual(marketQuestion("BTC price?", ["stocks"]), []);
  assert.deepEqual(marketQuestion("Tell me tomorrow's news", ["stocks"]), []);
});

test("only the public address survives reload, never model or signing drafts", () => {
  const address = "0x" + "12".repeat(20);
  const old = { provider: "Ollama", model: "local-model:7b", address, testnet: true };
  assert.deepEqual(
    preferences({ connections: { ...old, secret: "dummy", sign: true } }).connections,
    { address },
  );
  assert.deepEqual(connectionSettings({ address: "invalid" }), emptyConnections);
  assert.deepEqual(connectionSettings({ address: "0x" + "a".repeat(64) }), emptyConnections);
  assert.deepEqual(connectionSettings(undefined), emptyConnections);
});

import { assets, days, ranges, quoteHistory, symbols } from "../../lib/local/demo.ts";
test("each watchlist chart ends at the quote, and its 1D return matches the asset", () => {
  for (const symbol of symbols) {
    const { price, move } = assets[symbol];
    for (const period of ranges) {
      const series = quoteHistory(symbol, period);
      assert.equal(series.at(-1), price);
      assert(series.every((n) => Number.isFinite(n) && n > 0));
      const samples = (series.length - 1) / days[period];
      const open = series.at(-1 - samples);
      assert(Math.abs(100 * (price / open - 1) - move) < 1e-8);
    }
  }
});
test("overlapping intervals use the same prices for the same points in time", () => {
  const intraday = quoteHistory("NVDA", "1D");
  const week = quoteHistory("NVDA", "7D");
  const month = quoteHistory("NVDA", "30D");
  assert.deepEqual(
    intraday.filter((_, i) => i % 6 === 0),
    week.slice(-25),
  );
  assert.deepEqual(
    week.filter((_, i) => i % 4 === 0),
    month.slice(-43),
  );
  assert.notDeepEqual(intraday, quoteHistory("AAPL", "1D"));
});
