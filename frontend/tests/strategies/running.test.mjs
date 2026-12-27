import assert from "node:assert/strict";
import test from "node:test";
import { runningItems, observedBars } from "../../lib/strategies/running.ts";

const item = {
  id: "1",
  kind: "strategy",
  state: "active",
  spec: { executionMode: "testnet", account: "0xABC", symbol: "ETH" },
  result: { net: "999", points: [["", 999]] },
  testnet: { net: "-2" },
};
test("only active, bound Testnet strategies qualify and P&L filters ignore simulations", () => {
  const candidates = [
    item,
    { ...item, id: "2", testnet: null },
    { ...item, id: "3", testnet: { net: "2" } },
    { ...item, state: "paused" },
    { ...item, kind: "alert" },
    { ...item, id: "sample-1" },
    { ...item, source_id: "sample-source" },
    ...[{ executionMode: "simulation" }, { account: null }, { account: "0xdef" }].map((s) => ({
      ...item,
      spec: { ...item.spec, ...s },
    })),
  ];
  assert.equal(runningItems(candidates, "0xabc").length, 3);
  assert.equal(runningItems(candidates).length, 0);
  assert.equal(runningItems(candidates, "0xabc", "btc").length, 0);
  assert.deepEqual(runningItems(candidates, "0xabc", "eth", "loss"), [item]);
  assert.deepEqual(
    runningItems(candidates, "0xabc", "", "profit").map((i) => i.id),
    ["3"],
  );
});
const step = 14400000,
  t = Date.parse("2026-12-01T00:00Z");
const candle = (index, price) => ({
  t: new Date(t + index * step).toISOString(),
  price: String(price),
  open: "105",
  high: "130",
  low: "90",
});
const chart = {
  symbol: "hl:ETH",
  market: "perp",
  venue: "hyperliquid-testnet",
  range: "30D",
  interval: "4h",
  asOf: new Date(t + 4 * step + 3000).toISOString(),
  points: [candle(0, 110), candle(1, 120), candle(3, 108), candle(4, 105)],
};
const fill = (time, cash, quantity) => ({
  time: t + time,
  cash: String(cash),
  quantity: String(quantity),
});
const ledger = {
  symbol: "ETH",
  complete: true,
  fills: [
    fill(step, -100, 1),
    fill(step + 1, -205, 2),
    fill(2 * step, -95, 1),
    fill(4 * step + 5000, 15, 0),
  ],
};
test("order markers and mark-to-market stop at quote time, including gaps and partial fills", () => {
  const bars = observedBars(chart, ledger, "30D");
  assert.deepEqual(
    bars.map((b) => b.net),
    [null, 35, 13, 10],
  );
  assert.deepEqual(
    bars.map((b) => b.trades.length),
    [0, 2, 0, 0],
  );
  assert.equal(bars[2].gap, true);
  const short = { ...ledger, fills: [fill(-1, 120, -1)] };
  assert.deepEqual(
    observedBars(chart, short, "30D").map((b) => b.net),
    [10, 0, 12, 15],
  );
});
test("no invented candles or P&L on invalid OHLC, different venue, missing fills or aggregate-only receipts", () => {
  for (const patch of [
    { venue: "yahoo" },
    { symbol: "hl:BTC" },
    { market: "spot" },
    { points: [candle(0, 132)] },
    { points: [{ ...candle(0, 102), low: null }] },
  ])
    assert.deepEqual(observedBars({ ...chart, ...patch }, ledger, "30D"), []);
  for (const patch of [{ fills: [] }, { complete: false }])
    assert.ok(observedBars(chart, { ...ledger, ...patch }, "30D").every((b) => b.net === null));
});
