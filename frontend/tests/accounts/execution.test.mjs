import { test } from "node:test";
import assert from "node:assert/strict";
import { executionNotice, fillNotice, hasExecutionMode, receiptState } from "../../lib/accounts/execution.ts";

const en = (text) => text;
const zh = (_, text) => text;

test("only an explicit execution mode can be approved, regardless of data source", () => {
  for (const executionMode of [undefined, "legacy"]) {
    assert.equal(hasExecutionMode({ executionMode, source: "hyperliquid" }), false);
    assert.match(executionNotice(executionMode, en), /unverified/);
  }
  assert.equal(hasExecutionMode({ executionMode: "simulation" }), true);
  assert.match(executionNotice("simulation", zh), /不向交易所下单/);
  assert.equal(hasExecutionMode({ executionMode: "testnet" }), true);
  assert.match(executionNotice("testnet", en), /signing enabled/);
  assert.match(executionNotice("testnet", en, null), /Observation only, no orders/);
  assert.match(executionNotice("testnet", zh, null), /仅观察，不会送单/);
});

test("a price, a submission or a zero quantity cannot establish a fill", () => {
  assert.equal(receiptState("submitted", zh), "已提交");
  assert.equal(receiptState("unknown", zh), "待核对回执");
  assert.equal(receiptState("partial", zh), "部分成交");
  assert.equal(receiptState("filled", zh), "已成交");
  assert.equal(receiptState("cancel_incomplete", zh), "未全部撤销");
  assert.equal(receiptState("other", zh), "other");
  for (const totalSz of [undefined, null, "0.000", "invalid"]) {
    assert.equal(fillNotice({ totalSz, avgPx: "3000.12" }, en), "No confirmed fills");
  }
  assert.equal(
    fillNotice({ totalSz: "0.0100", avgPx: "3000.12" }, zh),
    "已成交数量 0.0100 @ 3000.12",
  );
});
