import { test } from "node:test";
import assert from "node:assert/strict";
import { stepTrail, resultCount } from "../../lib/chat/step-trail.ts";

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
    "0 articles",
  );
  assert.equal(
    resultCount(rows[2], (_, zh) => zh),
    "0 篇",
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
