import { test } from "node:test";
import assert from "node:assert/strict";
import { interpret, makeRule, ranges, replay, series, symbols } from "../lib/demo.ts";

test("parse a single, explicit buy proposal without losing the user's limits", () => {
  assert.deepEqual(interpret("If ETH drops 3% today, buy $100 of it.").rule, {
    ...makeRule("ETH", "drops", 3, 100),
    today: true,
  });
  assert.deepEqual(interpret("今天 SOL 涨 4%，买入 125 美元").rule, {
    ...makeRule("SOL", "rises", 4, 125),
    today: true,
  });
  assert.equal(interpret("If BTC drops 2%, buy $1,000.50.").rule.amount, 1000.5);
});

test("keep ambiguous or unsupported ideas out of the draft flow", () => {
  for (const text of [
    "Worried about the market",
    "If ETH falls 3% don't buy $100",
    "If ETH drops 3%, buy $100 of BTC",
    "If SOL rises 0%, buy $75",
    "ETH 跌 5% 不买 100 美元",
    "If BTC falls 2% or 5%, buy $200",
    "If SOL drops 2%, buy $100 or $500",
  ])
    assert.equal(interpret(text).rule, null, text);
});

test("replay is deterministic, with at most one fill per simulated day", () => {
  for (const asset of symbols)
    for (const side of ["drops", "rises"]) {
      const rule = makeRule(asset, side, 0.01, 75);
      const result = replay(rule);
      assert.deepEqual(replay(rule), result);
      assert.equal(result.points.length, 31);
      assert(result.fills > 0 && result.fills <= 30);
      assert.equal(result.cost, result.fills * 75);
      assert.equal(result.points.at(-1), result.net);
      assert.deepEqual(replay({ ...rule, pct: 99 }).points, Array(31).fill(0));
    }
});

test("each period ends at the disclosed net result including losses", () => {
  for (const period of ranges)
    for (const pnl of [0, -116.32, 2486.32]) {
      const points = series(pnl, period);
      assert.equal(points.at(-1), pnl);
      assert(points.every(Number.isFinite));
    }
});
