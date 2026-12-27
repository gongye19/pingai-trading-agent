import { test } from "node:test";
import assert from "node:assert/strict";
import { editConversation, sessionGroups } from "../../lib/chat/sessions.ts";
import { serverPart, withServer } from "../../lib/workspace/ownership.ts";

const session = (id) => ({ id, scope: { entry: "workspace" }, title: id, turns: [] });

test("newest pin is first across save and restore, unpin preserves recent order", () => {
  const data = {
    activeSession: "first",
    sessions: [session("first"), { ...session("old"), pinned: true }, session("last")],
    trials: [],
  };
  const first = { ...data, ...editConversation(data, "first", { pinned: true }, 10) };
  const last = { ...first, ...editConversation(first, "last", { pinned: true }, 20) };
  const saved = JSON.parse(JSON.stringify(serverPart(last)));
  const restored = withServer({ trials: [] }, saved);
  assert.deepEqual(
    sessionGroups(restored.sessions, "").pinned.map((s) => s.id),
    ["last", "first", "old"],
  );
  assert.equal(restored.activeSession, "first");
  const unpinned = editConversation(restored, "last", { pinned: false }, 30);
  assert.deepEqual(
    sessionGroups(unpinned.sessions, "").recent.map((s) => s.id),
    ["last"],
  );
  assert.equal(unpinned.sessions[2].pinnedAt, undefined);
});

test("deletion only clears the active selection if it was the target and leaves runs intact", () => {
  const data = {
    activeSession: "a",
    sessions: [session("a"), session("b")],
    trials: [{ id: "run", sessionId: "a" }],
  };
  const next = { ...data, ...editConversation(data, "b", undefined, 0) };
  assert.equal(next.activeSession, "a");
  const gone = { ...next, ...editConversation(next, "a", undefined, 0) };
  assert.equal(gone.activeSession, undefined);
  assert.deepEqual(gone.sessions, []);
  assert.deepEqual(gone.trials, data.trials);
  assert.deepEqual(editConversation(gone, "a", { pinned: true }, 9).sessions, []);
});
