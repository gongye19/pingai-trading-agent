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
