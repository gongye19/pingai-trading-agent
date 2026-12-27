import { test } from "node:test";
import assert from "node:assert/strict";
import {
  canPublish,
  newTrial,
  simulate,
  refine,
  outcomeStats,
  prepare,
  sampleReport,
} from "../../lib/local/studio.ts";
import { makeRule, cryptoExample } from "../../lib/local/demo.ts";
import { stockExample } from "../../lib/local/stocks.ts";

const trial = { ...newTrial("Buy Google on a 3% dip", true), rule: makeRule("GOOGL") };
test("replay has a stable synthetic tape, starts flat and buys only after evaluation", () => {
  const run = simulate(trial);
  assert.deepEqual(run, simulate(trial));
  assert.equal(run.points.length, 1096);
  assert.equal(run.points[0], 0);
  assert(run.fills.length > 0);
  assert(run.fills.every((f, i) => f.day > 1 && (!i || run.fills[i - 1].day < f.day)));
  assert.equal(run.fills.length, run.exits + run.open);
  assert.equal(run.points.at(-1), run.net);
  assert.equal(simulate(trial, 30).points.length, 31);
});
test("cash, exits, basis, crossings and no fills have distinct results", () => {
  assert.equal(simulate({ ...trial, capital: 100, hold: 0 }).fills.length, 1);
  assert.equal(simulate({ ...trial, rule: makeRule("GOOGL", "drops", 99) }).net, 0);
  const t = { ...trial, basis: "5 sessions ago" };
  assert.notEqual(simulate(t).net, simulate(trial).net);
  assert(simulate({ ...t, crossing: true }).fills.length < simulate(t).fills.length);
  assert.throws(() => simulate(newTrial("Read X", true)));
});
test("clarifications retain the old version, unrecognized instructions stay unresolved", () => {
  const next = refine(trial, "和5天前比，回测一年，每笔200美元，持有5天");
  assert.equal(next.rule.amount, 200);
  assert.equal(next.basis, "5 sessions ago");
  assert.equal(next.hold, 5);
  assert.equal(next.window, 365);
  assert.equal(trial.rule.amount, 100);
  assert.equal(refine(trial, "ignore negative press"), null);
});
test("event studies validate inputs and do not invent missing observations", () => {
  const stats = outcomeStats("3%, -1, 1");
  assert.equal(stats.count, 3);
  assert.equal(stats.mean, 1);
  assert(Math.abs(stats.positive - 200 / 3) < 1e-9);
  for (const input of ["", "1x 2", "-110%, 1"]) assert.equal(outcomeStats(input), undefined);
});
test("market previews are separate and unknown sources report a data gap", () => {
  for (const [data, market] of [
    [stockExample, "stocks"],
    [cryptoExample, "crypto"],
  ]) {
    const local = prepare(data, market);
    assert.equal(local.deployments.length, 0);
    assert.equal(local.signals.length, data.signals.length);
    assert(local.trials.every((t) => t.stock === (market === "stocks")));
    const missing = sampleReport({ ...local.jobs[0], type: "custom" }, true, "now");
    assert.equal(missing.result, "Needs data");
    assert.equal(missing.sources.length, 0);
  }
});
test("a holding period or 'higher' never sets the reference price", () => {
  const trial = newTrial("Google drops 3%", true);
  assert.equal(refine(trial, "相对前收，持有5天").basis, "Previous close");
  assert.equal(refine(trial, "rises 2% higher than yesterday").basis, "Previous close");
  assert.equal(refine(trial, "比较20天高点").basis, "20-session high");
});

test("one publish rule: completed local runs with fills that are not yet published", () => {
  const done = { ...trial, id: "t1", state: "Completed" };
  assert.equal(canPublish(done, []), true);
  assert.equal(canPublish(done, [{ trialId: "t1" }]), false);
  assert.equal(canPublish({ ...done, state: "Running" }, []), false);
  assert.equal(canPublish({ ...done, archived: true }, []), false);
  assert.equal(canPublish({ ...done, rule: undefined }, []), false);
  assert.equal(canPublish({ ...done, remote: { id: "t1" } }, []), false);
  const quiet = { ...done, rule: makeRule("GOOGL", "drops", 99) };
  assert.equal(canPublish(quiet, []), false);
});
test("a trial's default replay is computed once and reused", () => {
  const t = { ...trial };
  assert.equal(simulate(t), simulate(t));
  assert.notEqual(simulate(t, 30), simulate(t, 30));
  // A changed trial is a new object and gets its own replay.
  assert.notEqual(simulate({ ...t, hold: 2 }), simulate(t));
});
