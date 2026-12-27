import { test } from "node:test";
import assert from "node:assert/strict";
import {
  tradeLabel,
  tradeSymbol,
  canCheckReceipt,
  tradeSize,
  tradeTerms,
  tradeReceipt,
  incompleteTrade,
  receiptState,
} from "../../lib/accounts/execution.ts";

const en = (text) => text;
const zh = (_, text) => text;
const spot = {
  action: "order",
  market: "spot",
  asset: 10107,
  symbol: "@107",
  side: "sell",
  quantity: "123.456",
  price: "0.1001",
  notional: "12.3579456",
  tif: "Alo",
  reduceOnly: false,
};
const twap = { ...spot, action: "twap", minutes: 15, randomize: true, tif: undefined };

test("spot sells and cancellations keep the exact coin, precision and post-only policy", () => {
  assert.equal(incompleteTrade(spot), false);
  assert.equal(tradeSymbol({ ...spot, base: "ABC", quote: "USDC" }), "ABC/USDC (@107)");
  assert.equal(
    tradeSymbol({ ...spot, symbol: "ABC/USDC", base: "ABC", quote: "USDC" }),
    "ABC/USDC",
  );
  assert.match(
    tradeLabel({ ...spot, action: "cancel", oid: "112", side: "B" }, zh),
    /撤单 #112 · 买入/,
  );
  assert.equal(tradeLabel(spot, en), "Spot · Sell · Post-only");
  assert.equal(tradeLabel(spot, zh), "现货 · 卖出 · 只挂单");
  assert.equal(tradeSize(spot), "123.456 @107 × $0.1001 ≈ $12.3579456");
  assert.match(tradeTerms(spot, en), /Alo.*Cancel/);
  assert.match(tradeTerms(spot, zh), /Alo.*取消/);
  assert.equal(
    tradeLabel({ action: "cancel", market: "spot", symbol: "PURR/USDC", oid: "123" }, zh),
    "现货 · 撤单 #123",
  );
  assert.equal(incompleteTrade({ ...spot, price: undefined }), true);
  assert.equal(incompleteTrade({ ...spot, reduceOnly: true }), true);
  assert.match(tradeLabel({ ...spot, market: undefined }, en), /Perpetual.*short/);
});

test("TWAP shows duration, randomness, reduce-only and notional without implying a fixed price", () => {
  assert.equal(incompleteTrade(twap), false);
  assert.match(tradeTerms(twap, en), /15 min.*Randomized/);
  assert.match(tradeTerms({ ...twap, randomize: false }, zh), /15 分钟.*不随机/);
  assert.match(tradeLabel({ ...twap, market: "perp", reduceOnly: true }, zh), /永续.*只减仓.*TWAP/);
  assert.equal(tradeSize(twap), "123.456 @107 ≈ $12.3579456");
  for (const minutes of [5, 1440]) assert.equal(incompleteTrade({ ...twap, minutes }), false);
  for (const minutes of [4, 1441, 6.1, undefined])
    assert.equal(incompleteTrade({ ...twap, minutes }), true);
  assert.equal(incompleteTrade({ ...twap, randomize: undefined }), true);
});

test("TWAP acceptance and cancellation are not fills, timeouts never ask for a resend", () => {
  const twapId = "900719925474099312";
  const active = { state: "twap_active", spec: twap, result: { twapId } };
  assert.equal(receiptState(active.state, en), "TWAP accepted");
  assert.match(tradeReceipt(active, en), /900719925474099312.*No confirmed fills/);
  assert.equal(canCheckReceipt(active), true);
  const partial = { ...active, result: { twapId, totalSz: "0.100", avgPx: "0.03456" } };
  assert.match(tradeReceipt(partial, en), /Filled size 0.100 @ 0.03456/);
  assert.match(tradeReceipt({ ...partial, state: "cancelled" }, zh), /已成交数量 0.100/);
  const spec = { action: "twap_cancel", symbol: "@107", market: "spot", twapId };
  assert.equal(incompleteTrade(spec), false);
  assert.equal(incompleteTrade({ ...spec, twapId: 0 }), true);
  assert.match(tradeLabel(spec, en), /Cancel TWAP #900719925474099312/);
  assert.equal(tradeReceipt({ state: "cancelled", spec, result: {} }, zh), "已有成交不受影响。");
  assert.match(tradeReceipt({ state: "unknown", spec, result: {} }, en), /Do not resubmit/);
  assert.match(
    tradeReceipt({ state: "rejected", spec, result: { reason: "Declined" } }, en),
    /Declined/,
  );
  assert.match(
    tradeReceipt(
      { state: "partial", spec: spot, result: { oid: "42", totalSz: "0.12", avgPx: "1.23" } },
      zh,
    ),
    /#42.*已成交数量 0.12 @ 1.23/,
  );
});

test("IOC terms explain the displayed price bound without assuming a market order or fixed offset", () => {
  const child = { action: "order", tif: "Ioc", price: "1990" };
  assert.match(
    tradeTerms(child, en),
    /IOC.*immediately.*displayed protection price or better.*Cancel the remainder/,
  );
  assert.match(tradeTerms(child, zh), /IOC.*所示保护价或更优价格.*立即.*未成交部分自动取消/);
  for (const tr of [en, zh]) assert.doesNotMatch(tradeTerms(child, tr), /market|市价|0\.5%/i);
});

test("only a known TWAP receipt can reconcile missing slices after timeout", () => {
  const spec = twap;
  const result = { twapId: "900719925474099312", totalSz: "0.1", reason: "Timed out" };
  const timedOut = { state: "unknown", spec, result };
  assert.equal(canCheckReceipt(timedOut), true);
  assert.match(tradeReceipt(timedOut, en), /Do not resubmit.*Filled size 0.1.*Timed out/);
  for (const twapId of [undefined, null, "", "0", "invalid", 81])
    assert.equal(canCheckReceipt({ ...timedOut, result: { twapId } }), false);
  for (const state of ["cancelled", "filled", "rejected", "review"])
    assert.equal(canCheckReceipt({ ...timedOut, state }), false);
  assert.equal(canCheckReceipt({ ...timedOut, spec: { action: "twap_cancel" } }), false);
  assert.equal(
    canCheckReceipt({ ...timedOut, spec: { ...spec, twapId: "81" }, result: {} }),
    false,
  );
});
