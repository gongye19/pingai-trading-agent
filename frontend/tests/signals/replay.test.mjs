import { test } from "node:test";
import assert from "node:assert/strict";
import { replayAssumption } from "../../lib/signals/replay.ts";
import { eventOrderSize } from "../../lib/signals/conditional-order.ts";
import { tradeSize, tradeLabel } from "../../lib/accounts/execution.ts";

const en = (x) => x,
  zh = (_, x) => x;
const prefix = "Simulation only. One touch per UTC day. Incomplete days excluded. ";
const intro = " at the threshold, or at a 4h open that gapped past it. Exit at the UTC close. ";
const end = "No fees, funding, leverage or slippage.";
const quantity = prefix + "Fixed contract quantity" + intro + end;
const usd = prefix + "Fixed USD size" + intro + end;
const spec = {
  action: "order",
  symbol: "xyz:NVDA",
  quantity: "1.0000",
  leverage: 5,
  cross: false,
  side: "buy",
};
test("contract and USD simulations state their actual basis and reject a mismatched response", () => {
  assert.equal(replayAssumption(spec, quantity, en), quantity);
  assert.match(
    replayAssumption(spec, quantity, zh),
    /固定合约数量.*跳空.*不计手续费、资金费、杠杆或滑点/,
  );
  assert.equal(replayAssumption(spec, usd, zh), null);
  assert.equal(replayAssumption({ usd: 25 }, quantity, en), null);
  assert.match(replayAssumption({ usd: 25 }, usd, zh), /固定美元金额.*跳空.*杠杆/);
  assert.match(
    replayAssumption({ usd: 25 }, usd.replace(", leverage", ""), zh),
    /固定美元金额.*不计手续费、资金费或滑点/,
  );
  assert.match(
    replayAssumption(
      { ...spec, reduce: true },
      prefix + "Touches only. A reduce-only order needs a real position, so no P&L.",
      zh,
    ),
    /仅减仓.*不计算盈亏/,
  );
});
test("order and event quantity retain decimal places and are independent of partial fills", () => {
  const event = { kind: "trade", ref: "id", detail: { symbol: spec.symbol, totalSz: "0.25" } };
  const trades = [{ id: "id", spec }];
  assert.equal(tradeSize(spec), "1.0000 xyz:NVDA");
  assert.match(tradeLabel(spec, zh), /5× 逐仓/);
  assert.equal(eventOrderSize(event, en, trades), "Order size 1.0000 · 5× Isolated");
  assert.equal(
    eventOrderSize({ ...event, detail: { quantity: "1.0000" } }, en, trades),
    "Order size 1.0000 · 5× Isolated",
  );
  assert.equal(
    eventOrderSize({ ...event, detail: { quantity: "2.0000" } }, en, trades),
    "Order size 2.0000",
  );
  assert.equal(eventOrderSize({ ...event, ref: "other" }, zh, trades), "");
  assert.equal(eventOrderSize({ ...event, detail: { symbol: "NVDA" } }, zh, trades), "");
  assert.equal(
    eventOrderSize(
      { ...event, detail: { quantity: "2.000", leverage: 3, cross: true } },
      zh,
      trades,
    ),
    "委托数量 2.000 · 3× 全仓",
  );
  assert.equal(
    eventOrderSize({ ...event, kind: "alert", detail: spec }, en),
    "Order size 1.0000 · 5× Isolated",
  );
  assert.equal(eventOrderSize({ ...event, kind: "strategy", detail: spec }, en), "");
});
