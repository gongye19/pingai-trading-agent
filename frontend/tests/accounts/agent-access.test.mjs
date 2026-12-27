import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";
import { changedAgent } from "../../lib/accounts/execution.ts";
register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s,c,next){return next(s.startsWith(".")&&!s.endsWith(".ts")?s+".ts":s,c)}',
    ),
  import.meta.url,
);
const { readAgent, disableAgent, confirmAgent } =
  await import("../../lib/accounts/agent-access.ts");
const { reviewBlock } = await import("../../lib/strategies/strategy-board.ts");
const owner = "0x" + "1".repeat(40),
  id = "00000000-0000-4000-8000-000000000001",
  other = "00000000-0000-4000-8000-000000000002";
const result = {
  address: owner,
  id,
  available: true,
  manual: false,
  agentAddress: "0x" + "2".repeat(40),
  agentName: "PingAI-00000000",
  expiresAt: null,
  state: "disabled",
};
test("disabling requires the reviewed ID; stale confirmation, mismatched binding and wrong result are refused", async (t) => {
  let calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push([url, init.body && JSON.parse(init.body)]);
    return Response.json(result);
  });
  for (const invalid of [null, "", undefined, "unknown"])
    await assert.rejects(disableAgent(owner, invalid));
  assert.equal(calls.length, 0);
  await disableAgent(owner, id);
  assert.deepEqual(calls, [["/api/v1/wallet/agent/disable", { id }]]);
  await assert.rejects(disableAgent(owner, other));
  await assert.rejects(readAgent("0x" + "3".repeat(40)));
  await assert.rejects(confirmAgent(owner, { id: other, signature: "0x" + "a".repeat(130) }));
  assert.equal(calls.length, 4);
});
test("replacing an agent on the same address invalidates Testnet reviews but not simulation or unchanged manual authority", () => {
  const spec = { executionMode: "testnet", account: owner, amount: 50, agentId: id };
  const tr = (en) => en;
  assert(!changedAgent({}, null));
  assert(!changedAgent(spec, id));
  assert(changedAgent({}, id));
  assert(changedAgent(spec, null));
  assert(changedAgent(spec, other));
  assert.match(reviewBlock(spec, owner, tr, other), /authority/);
  assert.equal(reviewBlock(spec, owner, tr, id), undefined);
  assert.equal(reviewBlock({ ...spec, executionMode: "simulation" }, owner, tr, other), undefined);
});
