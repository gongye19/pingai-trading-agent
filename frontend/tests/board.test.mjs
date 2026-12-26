import { test } from "node:test";
import assert from "node:assert/strict";
import { boardCards, cardId, laneOf, setArchived, transition } from "../lib/board.ts";
import { cryptoExample } from "../lib/demo.ts";
import { prepare } from "../lib/studio.ts";

const data = prepare(cryptoExample, "crypto");
const experiment = { kind: "experiment", value: data.trials[0] };
const paper = { kind: "paper", value: data.strategies[0] };
const live = { kind: "live", value: { paperId: paper.value.id, active: true } };
const deployed = { ...data, deployments: [live.value] };

test("a trial must pass through paper, even when complete", () => {
  assert.equal(transition(data, experiment, "live", false), "paperFirst");
  assert.equal(transition(data, experiment, "paper", false), "publish");
  assert.equal(
    transition(data, { kind: "experiment", value: data.trials.at(-1) }, "paper", false),
    "finish",
  );
  const published = { ...data, strategies: [{ ...paper.value, trialId: experiment.value.id }] };
  assert(!boardCards(published).some((c) => cardId(c) === cardId(experiment)));
  assert(published.trials.includes(experiment.value));
});

test("the live lane only offers review for a running digital-asset paper card", () => {
  assert.equal(transition(data, paper, "live", false), "review");
  assert.equal(transition(data, paper, "live", true), "unsupported");
  assert.equal(
    transition(data, { kind: "paper", value: { ...paper.value, active: false } }, "live", false),
    "paused",
  );
  for (const lane of ["live", "archived", "experiment"])
    assert.equal(transition(deployed, paper, lane, false), "liveExists");
  assert.equal(transition(deployed, live, "paper", false), "returnPaper");
  const retained = { ...deployed, ...setArchived(deployed, live, true) };
  assert.equal(retained.strategies[0].active, true);
  assert.equal(retained.deployments[0].active, false);
  assert.equal(transition(retained, paper, "live", false), "review");
  const old = boardCards(retained).find((c) => c.kind === "live");
  assert.equal(transition(retained, old, "live", false), "reviewAgain");
});

test("archive keeps the underlying version, restore never starts execution", () => {
  const removed = { ...data, ...setArchived(data, paper, true) };
  const original = boardCards(removed).find((c) => cardId(c) === cardId(paper));
  assert.equal(laneOf(original), "archived");
  assert.equal(transition(removed, original, "live", false), "restoreFirst");
  assert.equal(transition(removed, original, "paper", false), "restore");
  const restored = setArchived(removed, original, false).strategies[0];
  assert.equal(restored.active, false);
  assert.equal(restored.version, paper.value.version);
  assert.equal(restored.pnl, paper.value.pnl);
  assert.equal(transition(data, paper, "experiment", false), "revise");
  const discard = setArchived(data, experiment, true);
  assert.equal(discard.trials[0].archived, true);
  assert.equal(
    transition(data, { kind: "experiment", value: discard.trials[0] }, "paper", false),
    "restoreFirst",
  );
});

test("legacy Testnet previews stay archived and local Mainnet drafts cannot run", async () => {
  const { restoreDrafts } = await import("../lib/board.ts");
  const [legacy, draft] = restoreDrafts([live.value, { ...live.value, target: "mainnet" }]);
  assert.equal(legacy.archived, true);
  assert.equal(legacy.target, undefined);
  assert.equal(legacy.active, false);
  assert.equal(draft.target, "mainnet");
  assert.equal(draft.active, false);
  assert.equal(laneOf({ kind: "live", value: legacy }), "archived");
  assert.equal(laneOf({ kind: "live", value: draft }), "live");
});
