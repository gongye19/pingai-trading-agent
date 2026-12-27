import test from "node:test";
import assert from "node:assert/strict";
import {
  backgroundTasks,
  finishTurn,
  ideaReceipt,
  reportIdeas,
  reportTrials,
  restoreChatTurn,
} from "../../lib/chat/sessions.ts";
import { serverPart, withServer } from "../../lib/workspace/ownership.ts";

const en = (text) => text;
const zh = (text, translated) => translated ?? text;
const chat = (id) => ({ id, title: id, scope: { entry: "workspace" }, turns: [] });
const idea = (id, state = "active", session_id = "a") => ({
  id,
  kind: "idea",
  state,
  session_id,
  spec: { title: "GOOGL outlook" },
  result: {},
});
const trial = (id, state = "Running", sessionId = "a") => ({
  id,
  sessionId,
  state,
  remote: { id, plan: { name: "ETH dip" } },
  window: 90,
  result: state === "Completed" ? { net: -41.25, drawdown: 2.5 } : undefined,
});
const roundTrip = (sessions) =>
  withServer({ trials: [] }, JSON.parse(JSON.stringify(serverPart({ sessions, trials: [] }))))
    .sessions;

test("only active one-off tasks in the selected session are waiting", () => {
  const items = [
    idea("i"),
    idea("b", "active", "b"),
    idea("done", "completed"),
    ...["alert", "strategy", "task"].map((kind) => ({ ...idea(kind), kind })),
  ];
  const runs = [
    trial("r"),
    trial("other", "Running", "b"),
    trial("old", "Cancelled"),
    trial("sample-ETH"),
  ];
  assert.deepEqual(
    backgroundTasks("a", items, runs).map((t) => t.id),
    ["i", "r"],
  );
  assert.deepEqual(
    backgroundTasks("b", items, runs).map((t) => t.id),
    ["b", "other"],
  );
  assert.deepEqual(backgroundTasks(undefined, items, runs), []);
});

test("success, failure, missing data and cancellation reach the originating chat once, including after reload", () => {
  const sessions = [chat("a"), chat("b")];
  const items = [
    idea("first", "completed"),
    idea("first", "completed"),
    idea("error", "failed", "b"),
    idea("lost", "completed", "deleted"),
  ];
  const runs = [
    trial("r", "Completed"),
    trial("r", "Completed"),
    trial("fail", "Failed", "b"),
    trial("missing", "Needs data", "b"),
    trial("cancel", "Cancelled", "b"),
    trial("gone", "Completed", "deleted"),
  ];
  const saved = roundTrip(reportTrials(reportIdeas(sessions, items, en), runs, en));
  assert.deepEqual(
    saved[0].turns.map((t) => t.ideaResult || t.trialResult),
    ["first", "r"],
  );
  assert.deepEqual(
    saved[1].turns.map((t) => t.ideaResult || t.trialResult),
    ["error", "fail", "missing", "cancel"],
  );
  assert(saved.every((s) => s.turns.every((t) => t.question === "")));
  assert.match(saved[0].turns[1].answer, /ETH dip.*-41.25 USD.*2.50%/);
  assert.match(saved[1].turns[1].answer, /failed/);
  assert.match(saved[1].turns[2].answer, /needs data/);
  assert.match(saved[1].turns[3].answer, /cancelled/);
  assert.equal(reportIdeas(saved, items, en), undefined);
  assert.equal(reportTrials(saved, runs, en), undefined);
  assert.equal(
    reportTrials(sessions, [{ ...trial("r", "Completed"), result: undefined }], en),
    undefined,
  );
});

test("a pending follow-up keeps its place, other sessions can finish, interrupted turns unblock delivery", () => {
  const pending = { ...chat("a"), turns: [{ question: "new", answer: "", pending: "p" }] };
  const runs = [trial("r", "Completed")],
    items = [idea("i", "completed")];
  assert.equal(reportTrials([pending], runs, en), undefined);
  assert.equal(reportIdeas([pending], items, en), undefined);
  const other = reportTrials([pending, chat("b")], [...runs, trial("r2", "Failed", "b")], en);
  assert.equal(other[0], pending);
  assert.equal(other[1].turns.length, 1);
  for (const turns of [
    finishTurn(pending.turns, "p", { question: "new", answer: "ok" }),
    pending.turns.map(restoreChatTurn),
  ]) {
    const done = reportTrials(reportIdeas([{ ...pending, turns }], items, en), runs, en);
    assert.deepEqual(
      done[0].turns.map((t) => t.question),
      ["new", "", ""],
    );
    assert.equal(done[0].turns[0], turns[0]);
  }
});

test("idea receipts preserve decimals and abbreviations, use one figure, and limit legacy text", () => {
  const result = {
    verdict: "supported",
    summary: "U.S. equities rose 3.25%. Another finding.",
    figures: [
      { label: "A", value: "3.25%" },
      { label: "B", value: "8%" },
    ],
  };
  const answer = (patch, tr = en) =>
    reportIdeas(
      [chat("a")],
      [{ ...idea("i", "completed"), result: { ...result, ...patch } }],
      tr,
    )[0].turns[0].answer;
  assert.equal(answer({}), "U.S. equities rose 3.25%.");
  assert.equal(
    answer({ summary: "U.S. equities rose over 90 days." }),
    "U.S. equities rose over 90 days (A 3.25%).",
  );
  assert.equal(
    answer(
      {
        summary: "近 30 天股价上涨。",
        figures: [
          { label: "周期", value: "30 天" },
          { label: "涨幅", value: "3.25%" },
        ],
      },
      zh,
    ),
    "近 30 天股价上涨（涨幅 3.25%）。",
  );
  assert.equal(answer({ summary: "股价上涨。第二句。" }, zh), "股价上涨（A 3.25%）。");
  assert.match(answer({ verdict: "inconclusive", summary: "观察期短。" }, zh), /无法判断/);
  assert(
    answer({
      summary: "长".repeat(500),
      figures: [{ label: "L".repeat(80), value: "8".repeat(80) }],
    }).length <= 150,
  );
  const old = {
    ideaResult: "abc",
    question: "Idea check · GOOGL",
    answer:
      "Historical research · 90 days\n\n**Mixed**\nU.S. equities rose 3.25%. Another finding.\n- A: 3.25%\n**Last 30 days**\nSomething else",
  };
  assert.equal(ideaReceipt(old, undefined, en), "U.S. equities rose 3.25%.");
  assert.equal(
    reportIdeas([{ ...chat("a"), turns: [old] }], [idea("abc", "completed")], en),
    undefined,
  );
});
