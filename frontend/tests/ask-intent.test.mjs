import { test } from "node:test";
import assert from "node:assert/strict";
import { localIntent, memoryIntent } from "../lib/ask-intent.ts";

test("memory requests: remember proposes, questions and management do not save", () => {
  assert.deepEqual(memoryIntent("记住：我偏好低回撤"), { kind: "remember", body: "我偏好低回撤" });
  assert.deepEqual(memoryIntent("Remember that I hold ETH"), {
    kind: "remember",
    body: "I hold ETH",
  });
  assert.equal(memoryIntent("记住我偏好什么？"), undefined);
  assert.deepEqual(memoryIntent("忘掉我的偏好"), { kind: "manage" });
  assert.deepEqual(memoryIntent("list memories"), { kind: "manage" });
  assert.equal(memoryIntent("ETH 现在多少钱"), undefined);
});

test("local intents only apply without server tools and respect negation", () => {
  assert.equal(localIntent("帮我关注英伟达新闻", false).tracking, true);
  assert.equal(localIntent("帮我关注英伟达新闻", true).tracking, false);
  assert.equal(localIntent("不要再帮我关注英伟达", false).tracking, false);
  assert.equal(localIntent("把这个策略发布到模拟盘", false).wantsPaper, true);
  assert.equal(localIntent("不要发布到模拟盘", false).wantsPaper, false);
  assert.equal(localIntent("回测：谷歌下跌 3% 就买入", true).requestRun, true);
  assert.equal(localIntent("取消回测", false).requestRun, false);
  // Tracking wins over a run request in the same message.
  const both = localIntent("帮我跟踪 ETH 每天整理", false);
  assert.equal(both.tracking, true);
  assert.equal(both.requestRun, false);
});
