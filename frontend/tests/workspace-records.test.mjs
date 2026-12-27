import assert from "node:assert/strict";
import { register } from "node:module";
import { test } from "node:test";
register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s, c, next) { return next(s.startsWith(".") && !s.endsWith(".ts") ? s + ".ts" : s, c); }',
    ),
  import.meta.url,
);
const { emptyStudio, workspaceRecords } = await import("../lib/workspace-records.ts");
const { cryptoExample } = await import("../lib/demo.ts");
const { stockExample } = await import("../lib/stocks.ts");

test("hide old workspace examples without changing storage or edited notes", () => {
  const edited = { ...stockExample.notes[0], text: "My research" };
  const data = {
    ...emptyStudio,
    ...cryptoExample,
    notes: [...cryptoExample.notes, ...stockExample.notes, edited],
    signals: [...cryptoExample.signals, { id: "own" }],
    events: [
      ...stockExample.events,
      { id: "feed:alert-own", title: "fake price" },
      { id: "own", title: "saved" },
    ],
    trials: [
      { id: "sample-ETH" },
      { id: "draft", state: "Draft" },
      { id: "real", state: "Running", remote: { id: "real", plan: {} } },
    ],
  };
  const before = structuredClone(data);
  const clean = workspaceRecords(data);
  assert.deepEqual(clean.notes, [edited]);
  assert.deepEqual(clean.signals, [{ id: "own" }]);
  assert.deepEqual(clean.events, [{ id: "own", title: "saved" }]);
  assert.deepEqual(clean.strategies, []);
  assert.deepEqual(
    clean.trials.map((t) => t.id),
    ["real"],
  );
  assert.deepEqual(data, before);
});

const { strategyBoard } = await import("../lib/strategy-board.ts");
test("board accepts only completed remote experiments with fills and reserves published sources", () => {
  const trial = (id, patch = {}) => ({
    id,
    state: "Completed",
    remote: { id, plan: { name: "Trend" } },
    result: { fills: [{}] },
    ...patch,
  });
  const strategy = (id, state, executionMode) => ({
    id,
    kind: "strategy",
    state,
    source_id: id + "-run",
    spec: { name: id, executionMode },
  });
  const records = [
    strategy("live", "active", "testnet"),
    strategy("sim", "active", "simulation"),
    strategy("old", "paused"),
    { ...strategy("closed", "cancelled"), result: { activeSince: "2026-12-27T01:00:00Z" } },
    { ...strategy("declined", "cancelled"), result: {} },
    strategy("review", "draft"),
    { id: "idea", kind: "idea", state: "completed", spec: {} },
  ];
  const trials = [
    trial("real"),
    trial("no", { result: { fills: [] } }),
    trial("sample-ETH"),
    trial("draft", { state: "Draft" }),
    trial("busy", { state: "Running" }),
    trial("wrong", { remote: { id: "other", plan: {} } }),
    trial("local", { remote: null }),
    trial("archived", { archived: true }),
    trial("review-run"),
    trial("declined-run"),
    trial("closed-run"),
    trial("live-run"),
  ];
  const board = strategyBoard(trials, records, "");
  const ids = (list) => list.map((i) => i.id);
  assert.deepEqual(ids(board.experiments), ["real", "review-run", "declined-run"]);
  assert.deepEqual(ids(board.current), ["live", "sim", "old"]);
  assert.deepEqual(ids(board.running), ["live", "sim"]);
  assert.deepEqual(ids(board.archived), ["closed"]);
  assert.deepEqual(ids(strategyBoard(trials, records, "trend").experiments), [
    "real",
    "review-run",
    "declined-run",
  ]);
});

test("Testnet review distinguishes a missing legacy account from an explicit unbound account", async () => {
  const { accountChanged } = await import("../lib/strategy-board.ts");
  const spec = { executionMode: "testnet", account: "0xabcd" };
  assert.equal(accountChanged(spec, "0xABCD"), false);
  assert.equal(accountChanged(spec, "0xcccc"), true);
  assert.equal(accountChanged(spec, null), true);
  assert.equal(accountChanged({ ...spec, account: null }, "0xcccc"), true);
  assert.equal(accountChanged({ ...spec, account: null }, undefined), false);
  assert.equal(accountChanged({ executionMode: "testnet" }, "0xcccc"), false);
  assert.equal(accountChanged({ executionMode: "simulation" }, "0xcccc"), false);
});
