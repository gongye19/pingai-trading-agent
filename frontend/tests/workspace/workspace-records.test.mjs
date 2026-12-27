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
const { emptyStudio, workspaceRecords } = await import("../../lib/workspace/workspace-records.ts");
const { cryptoExample } = await import("../../lib/local/demo.ts");
const { stockExample } = await import("../../lib/local/stocks.ts");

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

const { strategyBoard } = await import("../../lib/strategies/strategy-board.ts");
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

test("same-name experiments keep their own publication eligibility after a review is cancelled", () => {
  const trials = [30, 100, 131.25].map((amount, index) => {
    const id = "run-" + index;
    return {
      id,
      state: "Completed",
      remote: { id, plan: { name: "Same rule", symbol: "ETH", amount } },
      result: { fills: [{}] },
    };
  });
  const records = [
    { id: "declined", source_id: "run-1", state: "cancelled", result: {} },
    { id: "old-review", source_id: "run-2", state: "draft", result: {} },
    {
      id: "archived",
      source_id: "run-2",
      state: "cancelled",
      result: { activeSince: "2026-12-01T00:00:00Z" },
    },
  ].map((record) => ({ ...record, kind: "strategy", spec: { name: "Same rule" } }));

  for (const order of [records, records.toReversed()]) {
    const board = strategyBoard(trials, order, "same rule");
    assert.deepEqual(
      board.experiments.map((trial) => [trial.id, trial.remote.plan.amount]),
      [
        ["run-0", 30],
        ["run-1", 100],
      ],
    );
    assert.deepEqual(board.archived.map((item) => item.id), ["archived"]);
    assert.deepEqual(board.current, []);
  }
});

test("Testnet review distinguishes a missing legacy account from an explicit unbound account", async () => {
  const { accountChanged } = await import("../../lib/strategies/strategy-board.ts");
  const spec = { executionMode: "testnet", account: "0xabcd" };
  assert.equal(accountChanged(spec, "0xABCD"), false);
  assert.equal(accountChanged(spec, "0xcccc"), true);
  assert.equal(accountChanged(spec, null), true);
  assert.equal(accountChanged({ ...spec, account: null }, "0xcccc"), true);
  assert.equal(accountChanged({ ...spec, account: null }, undefined), false);
  assert.equal(accountChanged({ executionMode: "testnet" }, "0xcccc"), false);
  assert.equal(accountChanged({ executionMode: "simulation" }, "0xcccc"), false);
});

test("Testnet publication requires a reviewed account and bounded notional; simulation stays independent", async () => {
  const { reviewBlock, publicationRefusal } = await import("../../lib/strategies/strategy-board.ts");
  const en = (text) => text,
    zh = (_, text) => text;
  const spec = { executionMode: "testnet", account: "0xAAAA", amount: 10 };
  for (const amount of [10, 1000])
    assert.equal(reviewBlock({ ...spec, amount }, "0xaaaa", en), undefined);
  for (const amount of [undefined, NaN, 0, 9.99, 1000.01])
    assert.match(reviewBlock({ ...spec, amount }, "0xaaaa", zh), /10–1000 USD/);
  assert.match(reviewBlock(spec, "0xbbbb", zh), /账户已变更/);
  assert.match(reviewBlock({ ...spec, account: undefined }, "0xbbbb", en), /unknown/);
  assert.equal(reviewBlock({ ...spec, account: null }, undefined, en), undefined);
  assert.equal(reviewBlock({ executionMode: "simulation", amount: 5 }, "0xbbbb", zh), undefined);
  const detail =
    "Hyperliquid Testnet orders must be between 10 and 1000 USD each. Change the amount per trade.";
  assert.match(publicationRefusal(422, detail, zh), /每笔金额须为 10–1000 USD/);
  assert.match(
    publicationRefusal(409, "The Testnet account changed after this review. Review again.", en),
    /Account changed/,
  );
  assert.equal(publicationRefusal(502, detail, en), undefined);
  assert.equal(publicationRefusal(422, "Invalid parameters", zh), undefined);
});
