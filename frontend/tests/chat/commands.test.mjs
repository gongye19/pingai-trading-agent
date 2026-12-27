import test from "node:test";
import assert from "node:assert/strict";
import { offlineReply, workspacePage } from "../../lib/chat/commands.ts";
test("workspace offers internal links without taking arbitrary action", () => {
  assert.equal(workspacePage("查看我的交易账户"), "accounts");
  assert.equal(workspacePage("Open activity"), undefined);
  assert.equal(workspacePage("查看通知"), "notifications");
  assert.equal(workspacePage("查看策略看板"), "strategies");
  assert.equal(workspacePage("打开 https://example.com"), undefined);
  assert.equal(workspacePage("取消订单"), undefined);
});

test("offline requests neither propose nor claim a write", () => {
  for (const q of [
    "帮我关注英伟达新闻",
    "记住我喜欢 ETH",
    "回测 BTC 跌 3% 买入",
    "publish to paper",
    "track ETH daily",
  ]) {
    assert.deepEqual(
      offlineReply(q, (en) => en),
      {
        question: q,
        answer: "The Agent is offline. No action was taken.",
        evidence: "Offline",
      },
    );
    assert.equal(workspacePage(q), undefined);
  }
  assert.equal(workspacePage("查看跟踪列表"), "tracking");
  assert.match(offlineReply("查看实验", (_, zh) => zh).answer, /查看当前记录/);
});
