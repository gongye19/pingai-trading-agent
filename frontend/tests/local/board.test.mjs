import { test } from "node:test";
import assert from "node:assert/strict";
import { lanes, boardCards, cardId, laneOf, setArchived, transition } from "../../lib/local/board.ts";
import { cryptoExample } from "../../lib/local/demo.ts";
import { prepare } from "../../lib/local/studio.ts";

const data = prepare(cryptoExample, "crypto");
const paper = { kind: "paper", value: data.strategies[0] };
const live = { kind: "live", value: { paperId: paper.value.id, active: true } };
const deployed = { ...data, deployments: [live.value] };

test("the board and move menu only use strategy lanes and leave experiments intact", () => {
  assert.deepEqual(lanes, ["paper", "live", "archived"]);
  assert(data.trials.length);
  assert(boardCards(data).every((card) => card.kind !== "experiment"));
  assert.equal(setArchived(data, paper, true).trials, undefined);
});

test("the live lane only offers review for a running digital-asset paper card", () => {
  assert.equal(transition(data, paper, "live", false), "review");
  assert.equal(transition(data, paper, "live", true), "unsupported");
  assert.equal(
    transition(data, { kind: "paper", value: { ...paper.value, active: false } }, "live", false),
    "paused",
  );
  for (const lane of ["live", "archived"])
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
});

test("old drafts reopen as non-trading local previews and untargeted previews stay archived", async () => {
  const { restoreDrafts } = await import("../../lib/local/board.ts");
  const [legacy, draft] = restoreDrafts([live.value, { ...live.value, target: "mainnet" }]);
  assert.equal(legacy.archived, true);
  assert.equal(legacy.target, undefined);
  assert.equal(legacy.active, false);
  assert.equal(draft.target, "local");
  assert.deepEqual(restoreDrafts([{ ...draft, active: true }]), [draft]);
  assert.equal(draft.active, false);
  assert.equal(laneOf({ kind: "live", value: legacy }), "archived");
  assert.equal(laneOf({ kind: "live", value: draft }), "live");
});
