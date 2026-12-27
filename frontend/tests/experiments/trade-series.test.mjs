import test from "node:test";
import assert from "node:assert/strict";
import { closingPnL, tradeCounts, tradingAxis } from "../../lib/experiments/trade-series.ts";

test("the first close follows the initial balance and the next trading day can skip a weekend", () => {
  const bars = [
    { day: 2, date: "2026-12-18" },
    { day: 5, date: "2026-12-21" },
    { day: 6, date: "2026-12-22" },
  ];
  const full = closingPnL([0, 3, -5, 8], bars);
  assert.deepEqual(full, [3, -5, 8]);
  const recent = closingPnL([0, -7, 6], bars.slice(1));
  assert.deepEqual(recent, [-7, 6]);
  assert.equal(full[1], -5);
  assert.equal(recent[0], -7);
  assert.deepEqual(closingPnL([3, -5, 8], bars), full);
  assert.deepEqual(closingPnL([0, -12], [bars[2]]), [-12]);
  assert.equal(closingPnL([0, 3], bars), undefined);
  assert.equal(closingPnL([0, 3, NaN, 4], bars), undefined);
  assert.equal(closingPnL([], []), undefined);
});

test("both charts can round-trip every cursor position including single, flat and dense series", () => {
  for (const width of [232, 295, 1080])
    for (const count of [1, 2, 21, 30, 32, 90, 1095]) {
      const { x, indexAt, right, ticks } = tradingAxis(width, count, [108250, 108250, 0, 0]);
      assert(right + 8 < width - 9 * 7.6);
      assert.equal(indexAt(-40), 0);
      assert.equal(indexAt(width + 5), count - 1);
      assert.equal(ticks[0], 0);
      assert.equal(ticks.at(-1), count - 1);
      for (let i = 0; i < count; i++) assert.equal(indexAt(x(i)), i);
    }
});

test("actual sides include simultaneous exit and entry and distinguish a short sale from a buy", () => {
  const run = {
    candles: [{ trades: [{ side: "sell" }] }, { trades: [{ side: "buy" }, { side: "sell" }] }],
    fills: [{}, {}],
    exits: 1,
  };
  assert.deepEqual(tradeCounts(run, true), { buys: 1, sells: 2 });
  assert.deepEqual(tradeCounts({ ...run, candles: [] }, true), { buys: 1, sells: 2 });
  assert.deepEqual(tradeCounts({ ...run, candles: [] }, false), { buys: 2, sells: 1 });
  assert.deepEqual(tradeCounts({ candles: [{ trades: [] }], fills: [], exits: 0 }, false), {
    buys: 0,
    sells: 0,
  });
});
