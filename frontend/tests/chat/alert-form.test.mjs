import { test } from "node:test";
import assert from "node:assert/strict";
import {
  alertChecks,
  intervalLabel,
  alertPrompt,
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
  assert.match(alertQuestion(f, keep, en), /buy quantity 0.25 NVDA, valid for 7 days/);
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

test("reduce only the duplicated initial confirmation, keeping price conflicts and explicit terms", () => {
  const form = { ...f, missing: ["size", "expiry", "cadence"] };
  const english = `Please confirm this conditional order.
Noted: buy, Testnet mid now 212.9, so at or below 200 USD.
Still needed:
- How much NVDA to buy, or the USD notional to buy
- Expiry: today, 24h, 7d or 30d
- Polling interval, such as every 300s

It triggers once. No task, leverage change or order has been made.`;
  const chinese = `请确认这笔条件单。
已记下：买入，Testnet 中间价现为 212.9，按跌到或低于 200 美元时触发。
还需确认：
- 买入多少 NVDA，或按多少美元名义金额买入
- 有效期：今天、24 小时、7 天或 30 天
- 检查频率，例如每 300 秒

只触发一次。尚未创建任务、调整杠杆或下单。`;
  assert.equal(
    alertPrompt(form, english, en),
    "I’ve filled in suggested terms. You can edit them before review.",
  );
  assert.equal(alertPrompt(form, chinese, zh), "已填入建议参数，复核前可以修改。");
  for (const patch of [
    { price: null },
    { price: "200" },
    { price: "199" },
    { leverage: 3 },
    { usd: 50 },
    { quantity: "0.01" },
    { missing: ["trigger"] },
  ])
    assert.equal(alertPrompt({ ...form, ...patch }, chinese, zh), chinese);
  for (const answer of [english, chinese]) {
    const draft = initialInputs(form, answer);
    assert.equal(draft.unit, "usd");
    assert.equal(draft.size, "15");
    assert.equal(draft.leverage, "");
    assert.equal(draft.margin, "");
    assert.match(
      alertQuestion(form, draft, en),
      /buy 15 USD notional, valid for 7 days, check every 300 seconds/,
    );
    assert.equal(initialInputs({ ...form, usd: 30 }, answer).size, "30");
    assert.equal(initialInputs({ ...form, quantity: "0.010" }, answer).size, "0.010");
    assert.equal(initialInputs({ ...form, price: null }, answer).size, "");
  }
  const contracts = initialInputs(form, chinese.replace("买入，", "买入，2 张，"));
  assert.equal(contracts.unit, "contracts");
  assert.equal(contracts.size, "2");
  assert.equal(alertQuestion(form, contracts, zh), undefined);
  assert.match(
    alertQuestion(form, { ...contracts, perContract: "0.1" }, zh),
    /2 张合约，实际数量 0.2 NVDA/,
  );
  for (const answer of [
    english + "\nCheck these conflicting instructions.",
    chinese.replace("已记下：", "已记下：2 张，"),
    english.replace("212.9", "190.2"),
  ])
    assert.equal(alertPrompt(form, answer, en), answer);
});

test("review text preserves explicit position intent and leaves unspecified intent absent", () => {
  for (const side of ["buy", "sell"]) {
    const order = { ...f, side, usd: 50 };
    const inputs = initialInputs(order);
    assert.match(
      alertQuestion({ ...order, reduce: true }, inputs, en),
      /50 USD notional, reduce only,/,
    );
    assert.match(alertQuestion({ ...order, reduce: true }, inputs, zh), /50 美元，仅减仓，/);
    const open = { ...order, reduce: false };
    assert.match(
      alertQuestion(open, values, en),
      side === "buy" ? /open a long, 5x isolated/ : /open a short, 5x isolated/,
    );
    assert.match(
      alertQuestion(open, values, zh),
      side === "buy" ? /开多，逐仓 5 倍/ : /开空，逐仓 5 倍/,
    );
    assert.doesNotMatch(alertQuestion(order, inputs, en), /open a|reduce only/);
    assert.doesNotMatch(alertQuestion(order, inputs, zh), /开多|开空|减仓/);
    assert.equal(alertQuestion({ ...order, missing: ["reduce"] }, inputs, en), undefined);
    assert.equal(alertQuestion({ ...order, reduce: true }, values, en), undefined);
  }
});

test("display units stay exact and unresolved risk terms cannot be hidden by a default", () => {
  assert.equal(intervalLabel(300, zh), "5 分钟");
  assert.equal(intervalLabel(90, en), "90 sec");
  assert.equal(intervalLabel(3600, zh), "1 小时");
  const order = { ...f, usd: 15, missing: ["margin"] };
  const input = initialInputs(order);
  assert.equal(alertChecks(order, input).marginValid, false);
  assert.equal(alertQuestion(order, input, zh), undefined);
  assert.equal(alertChecks(order, { ...input, margin: "cross", leverage: "3" }).marginValid, true);
});
