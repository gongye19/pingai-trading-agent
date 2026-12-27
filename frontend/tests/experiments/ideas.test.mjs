import test from "node:test";
import assert from "node:assert/strict";
import { ideaQuestion, matchingIdeas } from "../../lib/experiments/ideas.ts";
import { workspacePage } from "../../lib/chat/commands.ts";
import { routeView } from "../../lib/workspace/route-view.ts";

test("idea history prefers original text and searches older hypotheses and results", () => {
  const legacy = {
    kind: "idea",
    state: "completed",
    spec: { title: "Short title", hypothesis: "ETH returns" },
    result: { summary: "Result 3.5%" },
  };
  const current = { ...legacy, question: "My original question?" };
  const rows = [legacy, current, { ...legacy, state: "draft" }, { ...legacy, kind: "strategy" }];
  assert.equal(ideaQuestion(current), current.question);
  assert.equal(ideaQuestion({ ...legacy, question: "  " }), legacy.spec.hypothesis);
  assert.equal(ideaQuestion({ ...legacy, spec: { title: "Title" } }), "Title");
  assert.deepEqual(matchingIdeas(rows, "ORIGINAL"), [current]);
  assert.deepEqual(matchingIdeas(rows, "eth"), [legacy, current]);
  assert.deepEqual(matchingIdeas(rows, "3.5%"), [legacy, current]);
});

test("chat links and the workspace separate ideas from historical strategy backtests", () => {
  const data = { trials: [], deployments: [], strategies: [] };
  for (const [prompt, expected] of [
    ["查看想法", "ideas"],
    ["Open Ideas", "ideas"],
    ["打开策略回测", "experiments"],
    ["Open strategy backtests", "experiments"],
    ["查看实验", "experiments"],
  ]) {
    assert.equal(workspacePage(prompt), expected);
    assert.equal(routeView(expected, data).view, expected);
  }
});
