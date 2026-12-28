import { test } from "node:test";
import assert from "node:assert/strict";
import { failedChatTurn, restoreChatTurn } from "../../lib/chat/sessions.ts";

const turn = { question: "Track ETH", answer: "Thinking…", evidence: "", pending: "request" };
const reload = (value) => restoreChatTurn(JSON.parse(JSON.stringify(value)));

test("unknown chat outcomes point to notifications across reloads", () => {
  for (const status of [0, 408, 409, 500, 502, 503, 504]) {
    const result = failedChatTurn(turn, status);
    assert.equal(result.retryable, false);
    assert.equal(result.pending, undefined);
    assert.match(result.answer, /notifications/);
    assert.equal(reload(result).retryable, false);
  }
  assert.equal(failedChatTurn(turn, 429, true).retryable, false);
  const interrupted = reload({ ...turn, retryable: true });
  assert.equal(interrupted.error, true);
  assert.equal(interrupted.retryable, false);
  assert.doesNotMatch(interrupted.answer, /try again/i);
  const legacy = { ...turn, pending: undefined, error: true };
  assert.equal(
    reload({ ...legacy, answer: "Request interrupted. Please try again." }).retryable,
    false,
  );
  assert.equal(reload({ ...legacy, answer: "Old error" }).retryable, undefined);
});

test("only clearly refused ordinary messages allow a manual retry", () => {
  for (const status of [400, 401, 403, 404, 413, 422, 429]) {
    const rejected = failedChatTurn(turn, status);
    assert.equal(reload(rejected).retryable, true);
    assert.equal(failedChatTurn({ ...turn, decision: "unconfirmed" }, status).retryable, false);
    assert.equal(failedChatTurn({ ...turn, approval: { run: "a" } }, status).retryable, false);
  }
});

test("legacy interruption prompts use the current inbox", () => {
  const old = {
    ...turn,
    pending: undefined,
    error: true,
    answer: "Reply interrupted. The request may still complete. Check Activity for the result.",
  };
  assert.match(reload(old).answer, /notifications/);
});

test("an unauthenticated chat needs a workspace check, never an automatic resend", () => {
  const rejected = reload(failedChatTurn(turn, 401));
  assert.equal(rejected.workspaceLost, true);
  assert.equal(reload({ ...turn, pending: undefined, error: true, retryable: true,
    answer: "Session expired. Reload to sign in again." }).workspaceLost, true);
  assert.equal(failedChatTurn(turn, 401, true).workspaceLost, undefined);
  assert.equal(failedChatTurn({ ...turn, decision: "unconfirmed" }, 401).workspaceLost, undefined);
  assert.equal(failedChatTurn(turn, 429).workspaceLost, undefined);
});
