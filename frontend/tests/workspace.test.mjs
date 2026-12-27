import { test } from "node:test";
import assert from "node:assert/strict";
import { interpret } from "../lib/demo.ts";
import { appendTurn, approvalState, finishTurn, reportIdeas, sessionFacts, sessionGroups } from "../lib/sessions.ts";
import { capEvents, eventTime, migrateEvents, MAX_EVENTS } from "../lib/events.ts";
import { localPart, serverPart, withServer } from "../lib/ownership.ts";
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
test("fixture events are labelled as samples and user events are not", () => {
  const [fixture, mine, stored] = migrateEvents([
    { id: "1", time: "2m ago", title: "ETH buy filled" },
    { id: "2", time: "Dec 27, 3:04 PM HKT", title: "Note saved" },
    { id: "3", time: "2026-12-27T07:04:00.000Z", title: "Chart changed" },
  ]);
  assert.equal(fixture.sample, true);
  assert.equal(mine.sample, undefined);
  assert.equal(stored.sample, undefined);
});
test("local events are capped on every write", () => {
  const events = Array.from({ length: MAX_EVENTS + 5 }, (_, i) => ({ id: String(i) }));
  const capped = capEvents({ events, notes: [] });
  assert.equal(capped.events.length, MAX_EVENTS);
  assert.equal(capped.events[0].id, "0");
  const small = { events: events.slice(0, 3) };
  assert.equal(capEvents(small), small);
  assert.equal(migrateEvents(events).length, MAX_EVENTS);
});
test("ISO event times follow the reader, older labels stay translatable text", () => {
  const tr = (s) => "[" + s + "]";
  assert.equal(eventTime("2m ago", tr, "en"), "[2m ago]");
  assert.equal(eventTime("Dec 27, 3:04 PM HKT", tr, "en", true), "3:04 PM");
  const iso = "2026-12-27T07:04:00.000Z";
  assert.equal(
    eventTime(iso, tr, "en"),
    new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }),
  );
  assert(!eventTime(iso, tr, "zh-CN").includes("["));
});
test("server-owned chats and runs split cleanly from browser data", () => {
  const chat = { id: "w", title: "", turns: [], scope: { entry: "workspace" } };
  const market = { id: "m", title: "", turns: [], scope: { entry: "market", markets: ["stocks"] } };
  const remote = { id: "r", remote: { id: "r" } };
  const local = { id: "l" };
  const data = {
    sessions: [chat, market],
    activeSession: "m",
    trials: [remote, local],
    notes: [],
    events: [],
  };
  assert.deepEqual(serverPart(data), { sessions: [chat], activeSession: null, trials: [remote] });
  const browser = localPart(data);
  assert.deepEqual(browser.sessions, [market]);
  assert.deepEqual(browser.trials, [local]);
  assert.equal(browser.activeSession, "m");
  const restored = withServer(browser, { ...serverPart(data), activeSession: "w" });
  assert.deepEqual(restored.sessions, [chat, market]);
  assert.deepEqual(restored.trials, [remote, local]);
  assert.equal(restored.activeSession, "w");
  // Local data never duplicates a server-owned record.
  assert.deepEqual(withServer(data, {}).sessions, [market]);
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

test("a finished idea check reports into its own chat once, and running ones wait", () => {
  const tr = (en) => en;
  const sessions = [
    { id: "a", title: "A", scope: { entry: "workspace" }, turns: [{ question: "q", answer: "x" }] },
    { id: "b", title: "B", scope: { entry: "workspace" }, turns: [] },
  ];
  const idea = (id, state, extra = {}) => ({
    id,
    kind: "idea",
    state,
    session_id: "a",
    spec: { title: "Biotech vs Nasdaq" },
    result: {},
    ...extra,
  });
  assert.equal(reportIdeas(sessions, [idea("1", "active")], tr), undefined);
  const done = idea("1", "completed", {
    result: { verdict: "refuted", summary: "XBI lagged.", figures: [{ label: "XBI", value: "-4.1%" }] },
  });
  const next = reportIdeas(sessions, [done], tr);
  const turn = next[0].turns.at(-1);
  assert.equal(turn.ideaResult, "1");
  assert.match(turn.answer, /\*\*Not supported\*\*\nXBI lagged\.\n- XBI: -4\.1%/);
  assert.equal(next[1], sessions[1]);
  assert.equal(reportIdeas(next, [done], tr), undefined);
  const failed = reportIdeas(sessions, [idea("2", "failed", { error: "Idea check unavailable: Timeout" })], tr);
  assert.match(failed[0].turns.at(-1).answer, /could not finish: Idea check unavailable/);
  assert.equal(reportIdeas(sessions, [idea("3", "completed", { session_id: "gone" })], tr), undefined);
});

test("ideas keep the primary finding, a distinct recent comparison or its failure", () => {
  const sessions = [{ id: "a", turns: [] }];
  const recent = {
    verdict: "mixed", period: "Nov 28 – Dec 27", summary: "Recent change",
    figures: [{ label: "ETH", value: "2%" }], caveats: ["Thin sample"], sources: ["Daily bars"],
  };
  function answer(days, extra) {
    const item = {
      id: "i", kind: "idea", session_id: "a", state: "completed", spec: { days },
      result: { summary: "Primary finding", period: "Main period", sources: ["Series"], ...extra },
    };
    return reportIdeas(sessions, [item], (en) => en)[0].turns[0];
  }
  const turn = answer(90, { recent });
  for (const value of ["Primary finding", "Main period", "Last 30 days", "Mixed", recent.period,
    recent.summary, "ETH: 2%", "Thin sample", "Daily bars"]) assert.ok(turn.answer.includes(value));
  assert.match(turn.evidence, /Series/);
  assert.doesNotMatch(answer(30, { recent }).answer, /Recent change/);
  assert.match(answer(90, { recent: null, recentError: "No data" }).answer, /Primary finding[\s\S]*No data/);
  assert.doesNotMatch(answer(90, {}).answer, /undefined|null/);
});

test("record references survive workspace sync for both follow-up and decision turns", () => {
  const records = [{ id: "1", kind: "alert", title: "UTC", at: "2026-12-27T01:00:00Z", state: "active" }];
  const turns = [{ records }, { decision: "approved", records }];
  const state = { sessions: [{ id: "a", scope: { entry: "workspace" }, turns }], trials: [] };
  const snapshot = JSON.parse(JSON.stringify(serverPart(state)));
  assert.deepEqual(withServer(localPart(state), snapshot).sessions[0].turns, turns);
});

test("only a pending direct trade can open its chat review after another message", () => {
  const approval = { id: "t", kind: "trade", run: "r" };
  const trade = { id: "t", kind: "trade", state: "review", expires: "2099-01-01T00:00:00Z" };
  assert.equal(approvalState(approval, [trade]), "ready");
  assert.equal(approvalState(approval, [{ ...trade, id: "another" }]), "unavailable");
  for (const state of ["rejected", "expired", "submitting", "filled", "unknown"]) {
    assert.equal(approvalState(approval, [{ ...trade, state }]), "closed");
  }
  assert.equal(approvalState(approval, [{ ...trade, expires: "2000-01-01T00:00:00Z" }]), "closed");
});

test("review links require the same draft and revision after a correction", () => {
  for (const kind of ["strategy", "alert"]) {
    const approval = { id: "a", kind, run: "r" };
    const draft = { id: "a", kind, state: "draft", revision: 2 };
    assert.equal(approvalState(approval, []), "unavailable");
    assert.equal(approvalState(approval, [draft], 1), "closed");
    assert.equal(approvalState(approval, [draft], 2), "ready");
    assert.equal(approvalState(approval, [{ ...draft, state: "cancelled" }], 2), "closed");
  }
});

test("a 409 closes only the matching run without attributing a decision, even on reload", () => {
  const approval = { id: "t", kind: "trade", run: "r" };
  const turns = [{ approval }, { approval: { ...approval, run: "other" } }, { pending: "p" }];
  const conflict = { decision: "conflict", error: true };
  const saved = JSON.parse(JSON.stringify(finishTurn(turns, "p", conflict, "r")));
  assert.equal(saved[0].approval.decided, undefined);
  assert.equal(approvalState(saved[0].approval, [{ id: "t", state: "review" }]), "closed");
  assert.deepEqual(saved[1], turns[1]);
  assert.deepEqual(saved[2], conflict);
  const failed = finishTurn(turns, "p", { decision: "unconfirmed" }, "r");
  assert.deepEqual(failed[0], turns[0]);
  for (const decision of ["approved", "declined"]) {
    const confirmed = finishTurn(turns, "p", { decision }, "r");
    assert.equal(confirmed[0].approval.decided, decision);
    assert.equal(confirmed[2].decision, decision);
  }
});
