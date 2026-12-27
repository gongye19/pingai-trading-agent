import assert from "node:assert/strict";
import { test } from "node:test";
import { ChatRequests, guidance, interrupt } from "../../lib/chat/chat-requests.ts";
import { finishTurn, preview } from "../../lib/chat/sessions.ts";

test("guidance aborts only the visible reply and old completion cannot release its replacement", () => {
  const requests = new ChatRequests();
  const a = requests.begin("a"),
    b = requests.begin("b");
  assert.notEqual(a.id, b.id);
  assert.equal(requests.begin("a"), undefined);
  const next = requests.begin("a", { pending: a.id });
  assert(a.controller.signal.aborted);
  assert(!b.controller.signal.aborted);
  assert.equal(next.previous, a.id);
  assert.equal(next.phase, "stopping");
  requests.finish("a", a.id);
  assert.equal(requests.begin("a", { pending: next.id }), undefined);
  assert.equal(requests.stop("a", a.id), false);
  next.phase = "reply";
  assert(requests.stop("a", next.id));
  assert(!requests.stop("a", next.id));
  assert(next.controller.signal.aborted);
  assert(!b.controller.signal.aborted);
  requests.dispose();
  assert(b.controller.signal.aborted);
});

test("a pending decision cannot be replaced, stopped, deleted or double submitted", () => {
  const requests = new ChatRequests();
  const review = requests.begin("x", undefined, true);
  assert.equal(requests.begin("x", undefined, true), undefined);
  assert.equal(requests.begin("x", { pending: review.id }), undefined);
  assert.equal(requests.stop("x", review.id), false);
  assert.equal(requests.discard("x", assert.fail), false);
  assert(!review.controller.signal.aborted);
  const other = requests.begin("y");
  const stopped = [];
  assert(requests.discard("y", (id) => stopped.push(id)));
  assert(other.controller.signal.aborted);
  assert.deepEqual(stopped, [other.id]);
  requests.finish("x", review.id);
  assert(requests.begin("x"));
});

test("interrupted prompts stay separate from guidance, with no partial answer or late write", () => {
  const first = {
    question: "original",
    pending: "a",
    answer: "placeholder",
    [preview]: { text: "partial" },
  };
  const thread = interrupt({ turns: [first] }, "a");
  const second = { question: "correction", pending: "b", priorQuestions: guidance(first) };
  const turns = [...thread.turns, second];
  assert.deepEqual(finishTurn(turns, "a", { answer: "late" }), turns);
  assert.deepEqual(turns[0], {
    question: "original",
    interrupted: true,
    error: true,
    answer: "",
    evidence: "",
  });
  assert.deepEqual(guidance(second), ["original", "correction"]);
  const chain = guidance({
    question: "last",
    priorQuestions: Array.from({ length: 12 }, (_, i) => String(i)),
  });
  assert.deepEqual(chain, ["0", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "last"]);
});
