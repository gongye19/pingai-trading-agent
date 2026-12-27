import { test } from "node:test";
import assert from "node:assert/strict";
import {
  reviewableCondition,
  noOrderYet,
  trackingExecution,
  orderTerms,
  triggerNotice,
  validOrderTerms,
} from "../../lib/signals/conditional-order.ts";
import { monitorGroups } from "../../lib/signals/monitors.ts";
const en = (x) => x,
  zh = (_, z) => z;
const sample = {
  symbol: "xyz:NVDA",
  side: "buy",
  threshold: 200,
  direction: "above",
  basis: "price",
  interval: 60,
  lasts: "24h",
  quantity: "1",
  leverage: 5,
  cross: false,
};
test("conditional quantity is in the exact market, independent of trigger and leverage", () => {
  assert.equal(orderTerms(sample, en), "Buy 1 xyz:NVDA · 5× Isolated");
  assert.equal(orderTerms(sample, zh), "买入 1 xyz:NVDA · 5× 逐仓");
  assert.match(triggerNotice(sample, en), /On trigger, set and verify/);
  assert.match(triggerNotice(sample, zh), /触发时先设置并核实/);
  const spec = { ...sample, quantity: "0.00001230", cross: true };
  assert.equal(orderTerms(spec, en), "Buy 0.00001230 xyz:NVDA · 5× Cross");
  const item = { kind: "alert", state: "paused", spec };
  for (const q of ["0.00001230", "全仓", "5×", "cross"])
    assert.deepEqual(monitorGroups([item], "tracking", q).paused, [item]);
});
test("USD with optional leverage and legacy reduce-only default", () => {
  const legacy = { symbol: "ETH", usd: 25, side: "sell" };
  assert.equal(orderTerms(legacy, en), "Sell $25 · Reduce only");
  assert.doesNotMatch(triggerNotice(legacy, en), /leverage/);
  assert.equal(
    orderTerms({ ...legacy, reduce: false, leverage: 50, cross: true }, zh),
    "卖出 $25 · 50× 全仓",
  );
  assert.equal(
    orderTerms({ ...sample, leverage: undefined, cross: undefined }, en),
    "Buy 1 xyz:NVDA",
  );
});
test("refuse ambiguous sizes and incomplete leverage pairs", () => {
  for (const patch of [
    { usd: 200 },
    { quantity: undefined },
    { quantity: 1 },
    { quantity: "0.00" },
    { quantity: "-1" },
    { quantity: "1e3" },
    { leverage: 0 },
    { leverage: 51 },
    { leverage: 2.5 },
    { cross: "false" },
    { leverage: undefined },
    { cross: undefined },
  ]) {
    assert.equal(validOrderTerms({ ...sample, ...patch }), false);
    assert.equal(orderTerms({ ...sample, ...patch }, zh), "订单参数不完整");
  }
});

test("conditional reviews need explicit trigger, frequency and duration for new terms", () => {
  assert.equal(reviewableCondition(sample), true);
  for (const key of ["interval", "threshold", "direction", "lasts"])
    assert.equal(reviewableCondition({ ...sample, [key]: undefined }), false);
  assert.equal(
    reviewableCondition({
      ...sample,
      quantity: undefined,
      usd: 100,
      cross: undefined,
      leverage: undefined,
      lasts: undefined,
    }),
    true,
  );
});

test("a hit, completed task or leverage update cannot establish order execution", () => {
  const item = { spec: sample, result: { hit: true, totalSz: "1", avgPx: "200" } };
  for (const state of ["completed", "triggered", "active", "expired", "paused"]) {
    assert.equal(trackingExecution({ ...item, state, execution: null }), undefined);
    assert.equal(trackingExecution({ ...item, state }), undefined);
  }
  assert.equal(
    trackingExecution({ ...item, execution: { id: "lev", state: "applied", result: {} } }),
    undefined,
  );
});
test("receipt state and exact verified quantity survive partial fills and cancellation", () => {
  const receipt = (state, result) =>
    trackingExecution({
      spec: sample,
      state: "completed",
      execution: { id: "trade", state, result },
    });
  for (const state of ["partial", "filled", "cancelled", "unknown"]) {
    const result = { totalSz: "0.123400", avgPx: "201.9100", oid: "123456789012345678" };
    assert.deepEqual(receipt(state, result), {
      id: "trade",
      state,
      filledSize: "0.123400",
      average: "201.9100",
      oid: result.oid,
      reason: undefined,
    });
  }
  assert.equal(
    receipt("rejected", { reason: "Rejected by exchange" }).reason,
    "Rejected by exchange",
  );
  for (const totalSz of [undefined, "0", "-1", "NaN"]) {
    const incomplete = receipt("filled", { totalSz, avgPx: "200" });
    assert.equal(incomplete.state, "unknown");
    assert.equal(incomplete.filledSize, undefined);
    assert.equal(incomplete.average, undefined);
  }
});

test("only explicit no-order snapshots before a trigger show Not executed", () => {
  for (const state of ["active", "paused"]) {
    const item = { state, execution: null, result: {} };
    assert.equal(noOrderYet(item), true);
    assert.equal(noOrderYet({ ...item, result: { hit: false } }), true);
    assert.equal(noOrderYet({ ...item, result: { hit: true } }), false);
    assert.equal(noOrderYet({ ...item, execution: undefined }), false);
  }
  for (const state of ["completed", "triggered", "expired", "cancelled", "failed"])
    assert.equal(noOrderYet({ state, execution: null, result: {} }), false);
});
