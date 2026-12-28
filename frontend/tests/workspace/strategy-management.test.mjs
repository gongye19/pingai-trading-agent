import assert from "node:assert/strict";
import { register } from "node:module";
import { test } from "node:test";

register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s,c,next){return next(s.startsWith(".")&&!s.endsWith(".ts")?s+".ts":s,c)}',
    ),
  import.meta.url,
);
const { managementBoard, ledgerNet, simulationNet } = await import("../../lib/strategies/strategy-board.ts");
const { validBudget, hasPerpetual, publishTestnet } =
  await import("../../lib/strategies/testnet-publication.ts");
const { setWorkspace } = await import("../../lib/api/research.ts");
const address = "0x" + "1".repeat(40),
  binding = { address, signing: true, agentId: "agent" };
const budget = { capital: 500, usd: 20 };
const plan = {
  symbol: "ETH",
  side: "long",
  condition: "Drop",
  hold: 3,
  days: 90,
  crossing: true,
  source: "hyperliquid",
  mode: "dsl",
  basis: "Previous close",
  direction: "drops",
  pct: 3,
};
const trial = {
  id: "target",
  remote: { id: "target", plan },
  state: "Completed",
  result: { fills: [{}] },
};
const draft = {
  id: "strategy",
  revision: 1,
  state: "draft",
  source_id: "target",
  kind: "strategy",
  spec: {
    ...plan,
    executionMode: "testnet",
    account: address,
    agentId: "agent",
    capital: 500,
    amount: 20,
  },
};
const simulated = { ...draft, spec: { ...draft.spec, executionMode: "simulation" } };

test("management separates simulations from Testnet and hides unverified ledgers", () => {
  const active = { ...draft, state: "active", result: { net: "1000" }, testnet: { net: "-1.23" } };
  const archived = { ...active, state: "cancelled", testnet: { net: null } };
  const legacy = { ...active, spec: {} };
  const all = {
    experiments: [trial],
    current: [active, simulated, legacy],
    archived: [archived, simulated, legacy],
  };
  assert.deepEqual(managementBoard(all), {
    experiments: [trial],
    current: [active],
    simulations: [simulated],
    archived: [archived, simulated],
  });
  assert.equal(ledgerNet(active), -1.23);
  assert.equal(simulationNet(active), undefined);
  assert.equal(simulationNet({ ...simulated, result: { net: "-2.5" } }), -2.5);
  for (const row of [archived, simulated, legacy]) assert.equal(ledgerNet(row), undefined);
});

test("perpetual lookup never substitutes a spot, a prefixed stock ticker or a partial match", async (t) => {
  t.mock.method(globalThis, "fetch", async (url) => {
    const query = new URL(url, "http://localhost").searchParams.get("q");
    return Response.json({
      query,
      source: "Hyperliquid Testnet",
      markets: [
        { kind: "perp", id: "hl:ETH", coin: "ETH" },
        { kind: "perp", id: "hl:xyz:GOOGL", coin: "xyz:GOOGL" },
        { kind: "spot", id: "hl:SPY", coin: "SPY" },
      ],
    });
  });
  assert.ok(await hasPerpetual("ETH"));
  assert.ok(await hasPerpetual("xyz:GOOGL"));
  for (const name of ["GOOGL", "SPY", "E", "eth"]) assert.equal(await hasPerpetual(name), false);
});

test("Testnet amounts require cents, per-order limits and sufficient capital", () => {
  for (const usd of [10, 1000]) assert.ok(validBudget({ usd, capital: 1000 }));
  for (const usd of [9.99, 1000.01, 12.001, NaN, 501])
    assert.equal(validBudget({ usd, capital: 500 }), false);
  assert.equal(validBudget({ usd: 100, capital: 1e8 }), false);
});

function fixture(t, values) {
  const calls = [];
  setWorkspace("foo");
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(init.headers["X-Workspace-Id"], "foo");
    calls.push([url, init.body && JSON.parse(init.body)]);
    const next = values.shift();
    assert.ok(next);
    return Response.json(next);
  });
  return calls;
}
const ops = (items = []) => ({ ...binding, items });
const publish = (review = binding) => publishTestnet(trial, review, budget, () => true);
test("one confirmation checks the exact draft and starts only its approved revision", async (t) => {
  const calls = fixture(t, [
    ops(),
    draft,
    ops([draft]),
    { ...draft, state: "active", revision: 2 },
  ]);
  await publish();
  assert.deepEqual(calls, [
    ["/api/v1/operations", undefined],
    ["/api/v1/prepare", { kind: "publish", target: trial.id, executionMode: "testnet", ...budget }],
    ["/api/v1/operations", undefined],
    ["/api/v1/command", { action: "start", id: draft.id, revision: 1 }],
  ]);
});
test("reject mismatched rules, account, agent, expiry of authority, offline or stale revision before start", async (t) => {
  const values = [];
  const calls = fixture(t, values);
  for (const update of [
    { condition: "changed" },
    { hold: 1 },
    { amount: 50 },
    { side: "short" },
    { pct: 4 },
    { account: null },
    { agentId: "new" },
    { executionMode: undefined },
  ]) {
    values.push(ops(), { ...draft, spec: { ...draft.spec, ...update } });
    await assert.rejects(publish(), { status: 409 });
  }
  for (const latest of [
    ops(),
    ops([{ ...draft, revision: 2 }]),
    { ...ops([draft]), agentId: null },
    { ...ops([draft]), signing: false },
    { ...ops([draft]), researchOnly: true },
    { ...ops([draft]), address: "0x" + "2".repeat(40) },
  ]) {
    values.push(ops(), draft, latest);
    await assert.rejects(publish(), { status: 409 });
  }
  values.push(ops([draft]));
  await assert.rejects(publish(), { status: 409 });
  assert.equal(
    calls.some(([url]) => url.endsWith("command")),
    false,
  );
  assert.equal(values.length, 0);
});
test("simulation fallback never starts or cancels a concurrent or previously seen draft", async (t) => {
  const calls = fixture(t, [ops(), simulated, ops([simulated]), simulated]);
  await assert.rejects(publish(), { status: 422 });
  await assert.rejects(publish({ ...binding, previous: simulated }), { status: 422 });
  assert.deepEqual(
    calls.map(([path]) => path),
    ["/api/v1/operations", "/api/v1/prepare", "/api/v1/operations", "/api/v1/prepare"],
  );
});

test("research-only changes prevent preparing a Testnet strategy even with an old signer", async (t) => {
  const calls = fixture(t, [{ ...ops(), researchOnly: true }]);
  await assert.rejects(publish(), { status: 409 });
  assert.deepEqual(calls, [["/api/v1/operations", undefined]]);
});

test("either research-only flag removes accounts, orders, conditional trades and related notifications", async () => {
  const { workspaceOperations } = await import("../../lib/api/operations.ts");
  const items = [
    draft,
    { kind: "task", id: "task" },
    { kind: "idea", id: "idea" },
    { kind: "alert", spec: { side: "buy" }, id: "order" },
    { kind: "alert", spec: {}, execution: { id: "trade" }, id: "executed" },
    { kind: "alert", spec: {}, id: "pure" },
  ];
  const events = [...items, { kind: "experiment", id: "test" }, { kind: "trade", id: "trade" }].map(
    ({ kind, id }) => ({ kind, ref: id, unread: true }),
  );
  const data = {
    ...ops(items),
    trades: [{ id: "trade" }],
    events,
    notifications: events,
    unread: events.length,
  };
  for (const result of [
    workspaceOperations(data, true),
    workspaceOperations({ ...data, researchOnly: true }),
  ]) {
    assert.equal(result.researchOnly, true);
    assert.equal(result.address, undefined);
    assert.equal(result.agentId, undefined);
    assert.equal(result.signing, false);
    assert.deepEqual(result.trades, []);
    assert.deepEqual(
      result.items.map((x) => x.id),
      ["task", "idea", "pure"],
    );
    assert.deepEqual(
      result.events.map((e) => e.ref),
      ["task", "idea", "pure", "test"],
    );
    assert.deepEqual(result.events, result.notifications);
    assert.equal(result.unread, 4);
  }
  assert.deepEqual(workspaceOperations(data), { ...data, researchOnly: false });
});
