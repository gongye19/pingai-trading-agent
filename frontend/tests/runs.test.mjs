import test from "node:test";
import assert from "node:assert/strict";
import { settle, changeRun, duration, paperLimits } from "../lib/studio.ts";
import { localAccount, demoFill, accounts } from "../lib/accounts.ts";
const trial = {
  id: "run1",
  sessionId: "a",
  state: "Running",
  started: 200,
  idea: "test",
  rule: { symbol: "GOOGL", direction: "drops", amount: 100, pct: 3 },
  window: 365,
  hold: 20,
  capital: 5000,
  basis: "Previous close",
};
const data = { events: [], trials: [trial], activeSession: "b" };
test("replay stays with its source, settles once, never interrupts another chat", () => {
  assert.equal(settle(data, 201, "now"), data);
  const done = settle(data, 200 + duration, "now");
  assert.equal(done.trials[0].state, "Completed");
  // The trial keeps its display label; the event keeps zone-safe ISO time.
  assert.equal(done.trials[0].date, "now");
  assert.ok(!Number.isNaN(Date.parse(done.events[0].time)) && done.events[0].time.endsWith("Z"));
  assert(done.trials[0].result.fills.length > 0);
  assert.equal(done.trials[0].sessionId, "a");
  assert.equal(done.activeSession, "b");
  assert.equal(settle(done, 40000, "now"), done);
  assert.equal(changeRun(done, { ...trial, state: "Cancelled" }), done);
});
test("cancel beats late completion and missing rules fail closed", () => {
  const canceled = changeRun(data, { ...trial, state: "Cancelled" });
  assert.equal(settle(canceled, 30000, "now"), canceled);
  assert.equal(
    settle({ ...data, trials: [{ ...trial, rule: undefined }] }, 30000, "now").trials[0].state,
    "Failed",
  );
});
test("new paper capital starts empty, simulated fills affect paper only", () => {
  const limits = paperLimits("发布到模拟盘，本金 5,000，每次买入 125");
  assert.deepEqual(limits, { capital: 5000, amount: 125 });
  const s = { ...limits, id: "p1", symbol: "GOOGL", trialId: "run1" };
  assert.equal(localAccount([s], []).positions.length, 0);
  const a = localAccount([s], [demoFill(s, 250, "10:30")]);
  assert.equal(a.available, 4875);
  assert.equal(a.positions[0].entry.strategy, "p1");
  assert(!accounts[1].orders.some((o) => o.strategy === "p1"));
});

test("server experiments never settle on the sample clock or publish via the board", async () => {
  const { transition } = await import("../lib/board.ts");
  const { trialTape } = await import("../lib/studio.ts");
  const pending = { ...trial, remote: { plan: { mode: "python" } } };
  const waiting = { ...data, trials: [pending] };
  assert.equal(settle(waiting, 50000, "now"), waiting);
  const result = { candles: [{ date: "2025-01-01" }], fills: [{ day: 1 }], points: [0, 1] };
  const completed = { ...pending, state: "Completed", result };
  assert.equal(trialTape(completed).candles, result.candles);
  assert.throws(() => trialTape(pending));
  assert.equal(transition(data, { kind: "experiment", value: completed }, "paper", true), "research");
});

test("a percentage-point drawdown is displayed once and stays tied to the latest run", async () => {
  const { latestFigures } = await import("../lib/report-facts.ts");
  const t = {
    ...trial,
    remote: { plan: { name: "GOOGL" } },
    state: "Completed",
    result: { net: 5.23, drawdown: 0.2443, fills: [{}], exits: 1 },
  };
  const q = "刚才回测的买入次数和最大回撤是多少？";
  assert.match(latestFigures(q, [t]).answer, /最大回撤 0\.24%/);
  assert.equal(latestFigures(q, [{ ...t, state: "Running" }, t]), undefined);
  assert.equal(latestFigures("解释这次回测的最大回撤", [t]), undefined);
});

import { latestFigures, withoutReports, restoreReport } from "../lib/report-facts.ts";
test("account snapshots omit report bodies and restore them from the server once", () => {
  const report = { fills: [{ day: 1 }], net: 12, exits: 1, drawdown: 2, candles: [] };
  const remote = { ...trial, state: "Completed", remote: { id: "run1" }, result: report, recent: report };
  const [saved] = withoutReports([remote, { ...trial, id: "local" }]);
  assert.equal(saved.result, undefined);
  assert.equal(saved.recent, undefined);
  assert.equal(saved.id, "run1");
  const restored = restoreReport({ trials: [saved] }, "run1", {
    status: "Completed",
    message: "",
    result: report,
  });
  assert.equal(restored.trials[0].result, report);
  assert.equal(restoreReport(restored, "run1", { status: "Completed", result: {} }), restored);
});
test("latest backtest figures follow the run started last, not the one changed last", () => {
  const run = (id, started, net) => ({
    ...trial,
    id,
    started,
    state: "Completed",
    remote: { id, plan: { name: id } },
    result: { fills: [{}], exits: 0, net, drawdown: 1 },
  });
  // B started later but A finished later, so A sits first in the list.
  const answer = latestFigures("上次回测的最大回撤是多少", [run("A", 1, 5), run("B", 2, 9)]);
  assert.match(answer.answer, /^B/);
});
