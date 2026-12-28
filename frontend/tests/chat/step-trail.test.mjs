import { test } from "node:test";
import assert from "node:assert/strict";
import { createPreview } from "../../lib/chat/sessions.ts";
import { failureLabel, phaseLabel, stepTrail, resultCount } from "../../lib/chat/step-trail.ts";

test("parallel news calls keep their own status in start order, ignoring legacy stage echoes", () => {
  const stage = { stage: "research", status: "done" };
  const calls = Array.from({ length: 12 }, (_, i) => ({
    step: i + 1,
    action: "read_news",
    status: i === 0 ? "start" : i % 4 === 1 ? "failed" : "done",
    detail: { count: 0 },
  }));
  const { rows, failed } = stepTrail([stage, ...calls, stage]);
  assert.deepEqual(rows, calls);
  assert.equal(failed, 3);
  assert.deepEqual(stepTrail([stage]), { rows: [stage], failed: 0 });
  assert.equal(
    resultCount(rows[0], (en) => en),
    "",
  );
  assert.equal(
    resultCount(rows[1], (en) => en),
    "",
  );
  assert.equal(
    resultCount(rows[2], (en) => en),
    "No matching articles",
  );
  assert.equal(
    resultCount(rows[2], (_, zh) => zh),
    "未找到相关新闻",
  );
});
test("short counts preserve the difference between requested bars and returned bars", () => {
  const bars = { action: "read_candles", status: "done", detail: { bars: 24, count: 23 } };
  assert.equal(
    resultCount(bars, (en) => en),
    "23/24 bars",
  );
  assert.equal(
    resultCount({ ...bars, detail: { bars: 24, count: 24 } }, (en) => en),
    "24 bars",
  );
  assert.equal(
    resultCount({ ...bars, detail: { bars: 24 } }, (en) => en),
    "",
  );
});

test("no market is distinct from an interrupted or rejected research step", () => {
  const en = x => x;
  const zh = (_, x) => x;
  const market = { step: 1, action: "find_hyperliquid_market", status: "done", detail: { count: 0 } };
  assert.equal(resultCount(market, en), "No matching market");
  assert.equal(resultCount({ ...market, action: "search_news" }, zh), "未找到相关新闻");
  assert.equal(resultCount({ ...market, status: "failed" }, en), "");
  assert.equal(stepTrail([market]).failed, 0);
  for (const reason of ["budget", "limited", "invalid", "data_issue", "unavailable"]) {
    assert.notEqual(failureLabel({ reason }, en), "Failed");
    assert.notEqual(failureLabel({ reason }, zh), "失败");
  }
  assert.equal(failureLabel({ action: "send_trade", reason: "budget" }, zh), "本轮操作已达上限");
  assert.equal(failureLabel({ action: "compute", reason: "invalid" }, en), "Invalid calculation");
  assert.equal(failureLabel({ action: "prepare_trade", reason: "invalid" }, zh), "请求未获受理");
  assert.equal(failureLabel({}, en), "Failed");
});

test("live status follows actual events, including parallel tools and text before a new call", () => {
  const live = createPreview("syncing");
  const label = () => phaseLabel(live.phase(), stepTrail(live.steps()).rows, (en) => en);
  assert.equal(label(), "Syncing conversation");
  live.requestPhase("waiting");
  live.append("");
  assert.equal(label(), "Waiting for model response");
  live.append("First part");
  assert.equal(label(), "Streaming answer");
  const call = (step, status) => live.progress({ step, action: "read_news", status });
  call(1, "start");
  call(2, "start");
  assert.equal(label(), "Running 2 tools");
  call(2, "failed");
  assert.equal(label(), "Running a tool");
  call(1, "done");
  assert.equal(label(), "Preparing answer");
  live.append("Second part");
  call(1, "done"); // Duplicate completion is ignored.
  assert.equal(label(), "Streaming answer");
  live.requestPhase("refreshing");
  assert.equal(label(), "Refreshing review status");
  assert.equal(live.steps().length, 2);
  assert.equal(live.read(), "First partSecond part");
});

test("approval and legacy progress have distinct phases without adding steps", () => {
  const live = createPreview("approval");
  const label = () => phaseLabel(live.phase(), stepTrail(live.steps()).rows, (_, zh) => zh);
  assert.equal(label(), "等待审批结果");
  live.progress({ stage: "review", status: "start" });
  assert.equal(label(), "正在调用工具");
  live.progress({ stage: "review", status: "done" });
  assert.equal(label(), "正在整理回答");
  live.append("收到");
  assert.equal(label(), "正在输出回答");
  assert.deepEqual(live.steps(), [{ stage: "review", status: "done" }]);
});
