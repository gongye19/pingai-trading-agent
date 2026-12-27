import { test } from "node:test";
import assert from "node:assert/strict";
import { makeRule, replay } from "../../lib/local/demo.ts";
import { simulate, newTrial, trialTape } from "../../lib/local/studio.ts";

const idea = { ...newTrial("GOOGL", true), rule: makeRule("GOOGL"), hold: 5 };
test("all candles and markers reconcile to recorded fills, exits, open lots and net P&L", () => {
  for (const stock of [true, false]) {
    const t = { ...idea, stock, rule: makeRule(stock ? "GOOGL" : "ETH", "drops", 1) };
    const { candles, run } = trialTape(t);
    assert.deepEqual(run, simulate(t));
    assert(candles.some((c) => c.trades.length === 2));
    let cash = t.capital;
    const open = new Map();
    let buys = 0,
      sells = 0;
    for (const [i, c] of candles.entries()) {
      assert(c.high >= Math.max(c.open, c.close) && c.low <= Math.min(c.open, c.close));
      for (const f of c.trades) {
        assert.equal(f.price, c.open);
        assert(Math.abs(f.price * f.quantity - f.amount) < 1e-8);
        if (f.side === "buy") {
          assert.equal(f.entryDay, c.day);
          assert.equal(run.fills[buys++].day, c.day);
          open.set(c.day, f.quantity);
          cash -= f.amount;
        } else {
          assert.equal(run.sales[sells++].day, c.day);
          assert.equal(candles[i - t.hold].day, f.entryDay);
          assert.equal(f.quantity, open.get(f.entryDay));
          open.delete(f.entryDay);
          cash += f.amount;
        }
      }
    }
    assert.equal(buys, run.fills.length);
    assert.equal(sells, run.exits);
    assert.equal(open.size, run.open);
    const net =
      cash + [...open.values()].reduce((sum, q) => sum + q * candles.at(-1).close, 0) - t.capital;
    assert(Math.abs(net - run.net) < 1e-7);
  }
});
test("replay is safe for old snapshots, no fills and buy-only strategies", () => {
  const { sales, ...old } = simulate(idea);
  assert.deepEqual(trialTape({ ...idea, result: old }).run.sales, sales);
  assert.equal(trialTape({ ...idea, result: { ...old, exits: 99 } }).candles.length, 0);
  const hold = trialTape({ ...idea, hold: 0 }, true);
  assert(hold.candles.every((c) => c.day <= 30 && c.trades.every((f) => f.side === "buy")));
  const no = trialTape({ ...idea, rule: makeRule("GOOGL", "drops", 99) });
  assert(no.candles.every((c) => !c.trades.length));
  const replayed = replay(makeRule("ETH"));
  assert.equal(replayed.candles.length, 30);
  assert.equal(replayed.candles.flatMap((c) => c.trades).length, replayed.fills);
  for (const c of replayed.candles)
    for (const fill of c.trades) {
      assert.equal(fill.side, "buy");
      assert(fill.price >= c.low && fill.price <= c.high);
    }
});
