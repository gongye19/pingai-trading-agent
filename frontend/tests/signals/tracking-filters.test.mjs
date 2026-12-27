import { test } from "node:test";
import assert from "node:assert/strict";
import { monitorGroups } from "../../lib/signals/monitors.ts";
import { filterTracking, noFilters } from "../../lib/signals/tracking-filters.ts";

const tracked = (id, symbol, side, state) => ({
  id,
  kind: "alert",
  state,
  spec: { symbol, side, threshold: 200 },
});
const items = [
  tracked("1", "xyz:NVDA", "buy", "paused"),
  tracked("2", "xyz:NVDA", "sell", "active"),
  tracked("3", "abc:NVDA", "buy", "active"),
  tracked("4", "BTC", "buy", "completed"),
  tracked("5", "ETH", "sell", "cancelled"),
  tracked("6", "xyz:NVDA", undefined, "active"),
  tracked("7", "xyz:NVDA", "buy", "draft"),
  { ...tracked("8", "BTC", "buy", "active"), kind: "task" },
];
const ids = (selection, query = "") =>
  filterTracking(monitorGroups(items, "tracking", query).all, { ...noFilters, ...selection }).map(
    (row) => row.id,
  );

test("Tracking filters intersect fields and search without merging same-name markets", () => {
  assert.deepEqual(ids({}), ["2", "3", "1", "4", "5"]);
  const fields = { symbol: ["xyz:NVDA"], side: ["buy"] };
  assert.deepEqual(ids(fields, "NVDA"), ["1"]);
  assert.deepEqual(ids({ ...fields, state: ["active"] }), []);
  assert.deepEqual(ids({ ...fields, state: ["paused"] }, "BTC"), []);
  assert.deepEqual(ids({ ...fields, state: ["paused"] }, "200"), ["1"]);
});
test("multiple values within one field are alternatives; clearing restores live rows and history", () => {
  assert.deepEqual(ids({ symbol: ["abc:NVDA", "BTC"], state: ["active", "completed"] }), [
    "3",
    "4",
  ]);
  assert.deepEqual(ids({ state: ["completed", "cancelled"] }), ["4", "5"]);
  assert.deepEqual(ids({ side: ["sell", "buy"] }, "NVDA"), ["2", "3", "1"]);
  assert.deepEqual(ids(noFilters).length, 5);
});
