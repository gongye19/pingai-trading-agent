import test from "node:test";
import assert from "node:assert/strict";
import { trialStamp } from "../../components/experiments/backtest-options.ts";

test("older records without dates never pass undefined to the Chinese formatter", () => {
  const format = (s) => s.replace("Dec", "12月");
  assert.equal(trialStamp(undefined, format), "");
  assert.equal(trialStamp("", format), "");
  assert.equal(trialStamp("Dec 27", format), " · 12月 27");
});
