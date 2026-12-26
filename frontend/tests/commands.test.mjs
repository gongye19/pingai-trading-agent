import test from "node:test";
import assert from "node:assert/strict";
import { workspacePage } from "../lib/commands.ts";
test("workspace offers internal links without taking arbitrary action", () => {
  assert.equal(workspacePage("查看我的交易账户"), "accounts");
  assert.equal(workspacePage("Open activity"), "activity");
  assert.equal(workspacePage("查看策略看板"), "strategies");
  assert.equal(workspacePage("打开 https://example.com"), undefined);
  assert.equal(workspacePage("取消订单"), undefined);
});
