import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";

// persist.ts imports its siblings without extensions, as Next does; resolve them to .ts here.
const hook = `export async function resolve(spec, context, next) {
  try { return await next(spec, context); }
  catch (e) { if (spec.startsWith(".") && !/\\.[a-z]+$/.test(spec)) return next(spec + ".ts", context); throw e; }
}`;
register("data:text/javascript," + encodeURIComponent(hook), import.meta.url);
const { bootstrap, flushSessions, hydrate, syncSessions } = await import("../../lib/workspace/persist.ts");

// A fake server with the same optimistic version check as POST /sessions.
const server = { version: 5, sessions: [{ id: "a", title: "A", scope: { entry: "workspace" }, turns: [] }] };
globalThis.fetch = async (url, init) => {
  const path = String(url).replace("/api/v1/", "");
  const reply = (status, body) => new Response(JSON.stringify(body), { status });
  if (path === "identity") return reply(200, { enabled: true, id: "u" });
  if (init?.method !== "POST") return reply(200, { ...server, trials: [] });
  const body = JSON.parse(init.body);
  if (body.version !== server.version) return reply(409, { detail: "Newer session history exists" });
  server.version += 1;
  server.sessions = body.sessions;
  return reply(200, { version: server.version });
};
const studio = (sessions) => ({ sessions, trials: [] });

test("a remount that reuses the startup snapshot cannot overwrite newer chats", async () => {
  const { history } = await bootstrap();
  const first = hydrate(studio([]), history);
  const newer = { id: "b", title: "B", scope: { entry: "workspace" }, turns: [] };
  const errors = [];
  syncSessions(studio([...first.sessions, newer]), (failed) => errors.push(failed));
  await flushSessions();
  assert.deepEqual(server.sessions.map((s) => s.id), ["a", "b"]);
  // Remount: the cached startup snapshot comes back without chat "b".
  const stale = hydrate(studio([]), history);
  syncSessions(stale, (failed) => errors.push(failed));
  await flushSessions();
  assert.deepEqual(server.sessions.map((s) => s.id), ["a", "b"]);
  assert.deepEqual(errors, [false, true]);
});

test("alert replay posts only the record ID and preserves missing data and failures", async (t) => {
  const { replayAlert } = await import("../../lib/api/operations.ts");
  const sample = { assumption: "Touches only", missingDays: 2, validDays: 28, hits: 0, net: null, entries: [] };
  const fetch = t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "/api/v1/alert-replay");
    assert.equal(init.method, "POST");
    assert.deepEqual(JSON.parse(init.body), { id: "a" });
    return Response.json(sample);
  });
  assert.deepEqual(await replayAlert("a"), sample);
  fetch.mock.mockImplementation(() => Response.json(null));
  await assert.rejects(replayAlert("a"), /Incomplete replay/);
  fetch.mock.mockImplementation(() => Response.json({}, { status: 503 }));
  await assert.rejects(replayAlert("a"), { status: 503 });
});
