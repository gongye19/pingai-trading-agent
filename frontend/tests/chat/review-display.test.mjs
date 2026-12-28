import { test } from "node:test";
import assert from "node:assert/strict";
import {
  visibleQuestion,
  reviewAnswer,
  repeatedReview,
  resentQuestion,
  visibleRecords,
} from "../../lib/chat/review-display.ts";
import { progressStep } from "../../lib/chat/sessions.ts";
const link = { kind: "alert", id: "a", revision: 1 },
  approval = { ...link, run: "run", decided: "approved" };
test("only synthetic decision questions and boilerplate approval prompts disappear", () => {
  for (const question of ["Approved", "已批准", "Declined", "已拒绝", "Request review"]) {
    assert.equal(visibleQuestion({ question, decision: "approved" }), "");
    assert.equal(visibleQuestion({ question }), question);
  }
  const answer = "Verify NVDA.\n\nReview the request in the dialog · 请在弹窗中核对后确认";
  assert.equal(reviewAnswer({ answer, approval }), "Verify NVDA.");
  assert.equal(reviewAnswer({ answer }), answer);
  assert.equal(
    reviewAnswer({ answer: "请核对这条消息中的卡片，再选择「批准」或「拒绝」。", approval }),
    "",
  );
});
test("only collapse the matching repeated record, never a different receipt or control", () => {
  const old = { approval, tools: [link] },
    next = { decision: "approved", tool: { ...link, revision: 2 } };
  assert.equal(repeatedReview([old, next], 1, next.tool), true);
  for (const other of [
    { ...link, id: "b" },
    { ...link, kind: "trade" },
    { ...link, operation: "pause" },
  ])
    assert.equal(repeatedReview([old, { ...next, tool: other }], 1, other), false);
  assert.equal(repeatedReview([old], 0, link), false);
});
test("progress history preserves isolated mode only with valid paired leverage", () => {
  const step = { action: "prepare_order_alert", status: "start", step: 1 };
  const detail = { quantity: "1", leverage: 5, cross: false };
  assert.deepEqual(progressStep({ ...step, detail }).detail, detail);
  for (const patch of [{ cross: undefined }, { cross: 0 }, { leverage: 51 }, { leverage: 1.5 }])
    assert.deepEqual(progressStep({ ...step, detail: { ...detail, ...patch } }).detail, {
      quantity: "1",
    });
});

test("research mode filters saved trading evidence without rewriting conversation history", () => {
  const records = [
    "trade",
    "strategy",
    "alert",
    "alert",
    "alert",
    "task",
    "idea",
    "experiment",
  ].map((kind, i) => ({ kind, id: String(i) }));
  const snapshot = structuredClone(records);
  const items = [
    { kind: "alert", id: "2", spec: {} },
    { kind: "alert", id: "3", spec: { side: "buy" } },
    { kind: "task", id: "4", spec: {} },
  ];
  assert.deepEqual(
    visibleRecords(records, items, true).map((r) => r.id),
    ["2", "5", "6", "7"],
  );
  assert.deepEqual(
    visibleRecords(records, [], true).map((r) => r.id),
    ["5", "6", "7"],
  );
  assert.equal(visibleRecords(records, items, false), records);
  assert.deepEqual(records, snapshot);
});

test("only a disconnected question followed by the same retry collapses", () => {
  const failed = { question: "ANT", workspaceLost: true, retryable: true, error: true };
  const next = { question: "ANT", answer: "Report" };
  assert.ok(resentQuestion([failed, next], 0));
  for (const different of [undefined, {question: "ETH"}, {...next, decision:"approved"},
    {...next, ideaResult:"report"}, {...next, trialResult:"trial"}])
    assert.equal(resentQuestion([failed, different], 0), false);
  assert.equal(resentQuestion([{...failed, approval}, next], 0), false);
  assert.equal(resentQuestion([{...failed, workspaceLost:false}, next], 0), false);
});
