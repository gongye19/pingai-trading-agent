import { test } from "node:test";
import assert from "node:assert/strict";
import { interpret } from "../lib/demo.ts";
import { appendTurn, migrateEvents, sessionFacts, sessionGroups } from "../lib/sessions.ts";
import { parseCommand } from "../lib/commands.ts";

test("session turns retain the original scope, without sharing history", () => {
  const session = { id: "a", scope: { entry: "market", markets: ["stocks"] }, turns: [], title: "" };
  const next = appendTurn(session, { question: "NVDA", answer: "184.62", symbol: "NVDA" });
  assert.equal(session.turns.length, 0);
  const last = appendTurn(next, { question: "What price?", answer: "184.62" });
  assert.equal(last.title, "NVDA");
  assert.equal(last.turns.length, 2);
  assert.deepEqual(last.scope, session.scope);
});
test("the old global read flag cannot overwrite individual read states", () => {
  const items = [{ id: "old" }, { id: "new", seen: false }, { id: "read", seen: true }];
  assert.deepEqual(
    migrateEvents(items, true).map((x) => x.seen),
    [true, false, true],
  );
  assert.deepEqual(
    migrateEvents(items, false).map((x) => x.seen),
    [false, false, true],
  );
});
test("commands are scoped to known page actions and draft bodies are inert", () => {
  const parse = (q) => parseCommand(q, interpret(q).asset);
  assert.deepEqual(parse("帮我打开通知"), { kind: "navigate", page: "activity" });
  assert.deepEqual(parse("Show NVDA 30D chart"), { kind: "chart", symbol: "NVDA", range: "30D" });
  assert.deepEqual(parse("查看苹果7天走势"), { kind: "chart", symbol: "AAPL", range: "7D" });
  assert.deepEqual(parse("暂停 BTC 策略"), { kind: "strategy", symbol: "BTC", active: false });
  assert.deepEqual(parse("回测：谷歌下跌 3% 就买入"), {
    kind: "experiments",
    body: "谷歌下跌 3% 就买入",
  });
  assert.deepEqual(parse("新建笔记：暂停 BTC 策略"), { kind: "note", body: "暂停 BTC 策略" });
  assert.deepEqual(parse("Add META to watchlist"), { kind: "watch", symbol: "META", follow: true });
  assert.deepEqual(parse("切换到简体中文"), { kind: "profile", field: "zh-CN" });
  for (const q of [
    "buy BTC",
    "不要暂停 BTC 策略",
    "删除实验",
    "Show ETH 5D chart",
    "show ETH and NVDA chart",
    "保存笔记：私钥",
    "click .primary",
    "打开实盘",
  ])
    assert.equal(parse(q), undefined);
});

test("market and notebook chats cannot read account activity or other sessions", () => {
  const data = {
    strategies: [{ id: "a" }, { id: "b" }],
    notes: [{ id: "note" }],
    events: [{ strategy: "a" }, { strategy: "b" }, { area: "Settings" }],
  };
  for (const scope of [
    { entry: "market", markets: ["stocks"] },
    { entry: "notebook", note: "note" },
  ])
    assert.deepEqual(sessionFacts(scope, data), { strategies: [], events: [] });
  assert.deepEqual(sessionFacts({ entry: "strategy", strategy: "b" }, data), {
    strategies: [{ id: "b" }],
    events: [{ strategy: "b" }],
  });
  assert.deepEqual(sessionFacts({ entry: "workspace" }, data).events, [
    { strategy: "a" },
    { strategy: "b" },
  ]);
});

test("chat sidebar keeps recent order and searches pinned titles, questions and replies", () => {
  const chats = [
    { id: "a", title: "Quarterly outlook", turns: [{ question: "NVDA", answer: "Revenue growth" }] },
    {
      id: "b",
      pinned: true,
      title: "Earnings",
      turns: [{ question: "Which day?", answer: "Thursday" }],
    },
    { id: "c", title: "我的策略", turns: [] },
  ];
  const all = sessionGroups(chats, "");
  assert.deepEqual(all.pinned, [chats[1]]);
  assert.deepEqual(all.recent, [chats[0], chats[2]]);
  assert.deepEqual(sessionGroups(chats, " nvda ").recent, [chats[0]]);
  assert.deepEqual(sessionGroups(chats, "thursday").pinned, [chats[1]]);
  assert.deepEqual(sessionGroups(chats, "策略").recent, [chats[2]]);
  assert.equal(appendTurn(chats[1], { question: "Follow-up", answer: "reply" }).pinned, true);
});
