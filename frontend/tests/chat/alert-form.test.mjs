import { test } from "node:test";
import assert from "node:assert/strict";
import {
  alertQuestion,
  baseQuantity,
  initialInputs,
  usableQuote,
} from "../../lib/chat/alert-form.ts";
const f = {
  symbol: "xyz:NVDA",
  side: "buy",
  threshold: 200,
  direction: "below",
  basis: "price",
  price: "212.9",
  interval: 300,
  lasts: "7d",
};
const en = (a) => a,
  zh = (_, b) => b;
const values = {
  ...initialInputs(f),
  unit: "quantity",
  size: "0.25",
  margin: "isolated",
  leverage: "5",
};
test("only the explicit market and untriggered server quote can prefill the conditional request", () => {
  assert.equal(alertQuestion(f, initialInputs(f), en), undefined);
  for (const patch of [
    { symbol: "xyz:NVDA buy" },
    { price: "" },
    { price: "NaN" },
    { price: null },
    { direction: null },
    { side: null },
    { threshold: null },
    { cross: "false" },
    { price: "200" },
    { price: "180" },
    { direction: "above" },
    { basis: "utc_open" },
    { usd: 20, quantity: "1" },
  ])
    assert.equal(usableQuote({ ...f, ...patch }), false);
  for (const patch of [
    { size: "0" },
    { size: "0.123456789" },
    { size: "1e3" },
    { unit: "" },
    { margin: "" },
    { leverage: "51" },
    { leverage: "" },
    { interval: "59" },
    { interval: "604801" },
  ])
    assert.equal(alertQuestion(f, { ...values, ...patch }, en), undefined);
});
test("send one readable conditional request with explicit direction and exact base quantity", () => {
  assert.equal(
    alertQuestion(f, values, zh),
    "跟踪 Hyperliquid Testnet xyz:NVDA 永续合约，中间价跌到或低于 200 美元时买入，实际数量 0.25 NVDA，逐仓 5 倍，有效 7 天，每 300 秒检查一次。",
  );
  assert.equal(
    alertQuestion(f, values, en),
    "Track Hyperliquid Testnet xyz:NVDA perpetual. If the mid price is at or below 200 USD, buy quantity 0.25 NVDA, 5x isolated, valid for 7 days, check every 300 seconds.",
  );
});
test("contract count requires an explicit conversion, not the mid, threshold or leverage", () => {
  const count = { ...values, unit: "contracts", size: "3" };
  assert.equal(alertQuestion(f, count, en), undefined);
  assert.equal(baseQuantity({ ...count, perContract: "0.00000001" }), "0.00000003");
  assert.equal(baseQuantity({ ...count, perContract: "10" }), "30");
  assert.match(
    alertQuestion(f, { ...count, perContract: "0.1" }, zh),
    /3 张合约，实际数量 0.3 NVDA/,
  );
});
test("amount, editable schedule and margin mode stay independent of quoted price", () => {
  const existing = { ...f, usd: 50, price: "198.99", direction: "above", cross: true, leverage: 3 };
  const usd = { ...initialInputs(existing), interval: "60", lasts: "24h" };
  assert.match(
    alertQuestion(existing, usd, en),
    /at or above 200 USD, buy 50 USD notional, 3x cross, valid for 24 hours, check every 60 seconds/,
  );
  assert.equal(alertQuestion(existing, { ...usd, size: "1.123" }, en), undefined);
  const closing = { ...f, reduce: true, side: "sell", quantity: "0.08" };
  assert.match(
    alertQuestion(closing, initialInputs(closing), zh),
    /卖出，实际数量 0.08 NVDA，仅减仓/,
  );
  assert.equal(alertQuestion(closing, values, zh), undefined);
});

test("leaving both margin fields empty preserves existing settings for USD and base orders", () => {
  const keep = { ...initialInputs(f), unit: "quantity", size: "0.25" };
  assert.match(
    alertQuestion(f, keep, en),
    /buy quantity 0.25 NVDA, valid for 7 days/,
  );
  assert.match(
    alertQuestion(f, { ...keep, unit: "usd", size: "50" }, zh),
    /名义金额 50 美元，有效 7 天/,
  );
  assert.equal(
    alertQuestion(f, { ...keep, unit: "usd", size: "50" }, en),
    "Track Hyperliquid Testnet xyz:NVDA perpetual contract. If the mid price is at or below 200 USD, buy 50 USD notional, valid for 7 days, check every 300 seconds.",
  );
  assert.equal(alertQuestion(f, { ...keep, margin: "cross" }, zh), undefined);
  assert.equal(alertQuestion(f, { ...keep, leverage: "2" }, en), undefined);
  assert.equal(alertQuestion({ ...f, cross: false }, keep, en), undefined);
});

test("default to an empty base quantity while preserving explicit size and unit", () => {
  const blank = initialInputs(f);
  assert.equal(blank.unit, "quantity");
  assert.equal(blank.size, "");
  assert.equal(alertQuestion(f, blank, en), undefined);
  assert.equal(initialInputs({ ...f, quantity: "0.0100" }).size, "0.0100");
  const amount = initialInputs({ ...f, usd: 25 });
  assert.equal(amount.unit, "usd");
  assert.equal(amount.size, "25");
});
