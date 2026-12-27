import { test } from "node:test";
import { register } from "node:module";
import assert from "node:assert/strict";
register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s,c,next){return next(s.startsWith(".")&&!s.endsWith(".ts")?s+".ts":s,c)}',
    ),
  import.meta.url,
);
const { planInput, previewPlan, listPlans, decidePlan } = await import("../../lib/api/advanced.ts");
const { setWorkspace } = await import("../../lib/api/research.ts");
const address = "0x" + "1".repeat(40),
  leader = "0x" + "2".repeat(40),
  binding = { address, agentId: null };
const spec = {
  kind: "iceberg",
  durationMinutes: 60,
  count: 3,
  intervalSeconds: 30,
  limit: 2500,
  legs: [{ symbol: "ETH", side: "buy", usd: 12.34, reduce: false }],
};
const plan = {
  ...binding,
  spec,
  id: "00000000-0000-4000-8000-000000000001",
  revision: 1,
  state: "review",
  tradeIds: [],
  completed: 0,
  total: 3,
  budgetUsd: "37.02",
  expiresAt: "2099-12-01T00:00:00Z",
  anchor: null,
  reason: null,
};

test("each mode sends only its own parameters, preserving the market case and each leg's side", () => {
  const form = new FormData();
  const fields = {
    durationMinutes: "60",
    count: "3",
    intervalSeconds: "30",
    limit: "2500",
    symbol: "ETH",
    action0: "buy",
    usd0: "12.34",
    trailPct: "2.1",
    leader,
    asset: "xyz:NVDA",
    direction0: "above",
    price0: "200",
    direction1: "below",
    price1: "13",
  };
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  form.append("asset", "TEST");
  assert.deepEqual(planInput("iceberg", form), spec);
  const common = { durationMinutes: 60, legs: spec.legs };
  assert.deepEqual(planInput("copy", form), { ...common, kind: "copy", leader, count: 3 });
  assert.deepEqual(planInput("conditional", form), {
    ...common,
    kind: "conditional",
    conditions: [
      { symbol: "xyz:NVDA", direction: "above", price: 200 },
      { symbol: "TEST", direction: "below", price: 13 },
    ],
  });
  form.set("action0", "buy_reduce");
  assert.deepEqual(planInput("trailing", form), {
    kind: "trailing",
    durationMinutes: 60,
    trailPct: 2.1,
    legs: [{ ...spec.legs[0], reduce: true }],
  });
  form.append("symbol", "BTC");
  form.append("action1", "sell");
  form.append("usd1", "99.99");
  assert.deepEqual(planInput("multi_leg", form).legs, [
    { ...spec.legs[0], reduce: true },
    { symbol: "BTC", side: "sell", usd: 99.99, reduce: false },
  ]);
});
test("preview never confirms. confirm and cancel send only the server ID and current revision", async (t) => {
  setWorkspace("sample");
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(init.headers["X-Workspace-Id"], "sample");
    calls.push([url, init.method, init.body && JSON.parse(init.body)]);
    if (url.endsWith("list")) return Response.json({ items: [plan] });
    if (url.endsWith("confirm")) return Response.json({ ...plan, state: "active", revision: 2 });
    if (url.endsWith("cancel")) return Response.json({ ...plan, state: "cancelled", revision: 3 });
    return Response.json(plan);
  });
  const preview = await previewPlan(spec, binding);
  assert.deepEqual(calls, [["/api/v1/advanced/preview", "POST", { ...spec, ...binding }]]);
  const active = await decidePlan(preview, "confirm", binding);
  await decidePlan(active, "cancel", binding);
  assert.deepEqual(await listPlans(), [plan]);
  assert.deepEqual(calls.slice(1), [
    ["/api/v1/advanced/confirm", "POST", { id: plan.id, revision: 1 }],
    ["/api/v1/advanced/cancel", "POST", { id: plan.id, revision: 2 }],
    ["/api/v1/advanced/list", "GET", undefined],
  ]);
});
test("no approval for changed authority, expired or malformed reviews. no automatic retry on conflict", async (t) => {
  let calls = 0;
  t.mock.method(globalThis, "fetch", async () => {
    calls++;
    return Response.json({ detail: "Changed" }, { status: 409 });
  });
  for (const partial of [
    { address: leader },
    { agentId: "other" },
    { budgetUsd: "37.00" },
    { total: 4 },
    { expiresAt: "2020-01-01T00:00:00Z" },
    { state: "active" },
    { spec: { ...spec, limit: null } },
  ])
    await assert.rejects(decidePlan({ ...plan, ...partial }, "confirm", binding));
  await assert.rejects(decidePlan({ ...plan, state: "executing" }, "cancel", binding));
  await assert.rejects(previewPlan({ ...spec, intervalSeconds: 1800 }, binding));
  assert.equal(calls, 0);
  await assert.rejects(decidePlan(plan, "confirm", binding), { status: 409 });
  assert.equal(calls, 1);
});

test("proxy allows only list reads and three explicit writes", async (t) => {
  const route = await import("../../app/api/v1/[...path]/route.ts");
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push([url.pathname, init.method]);
    return Response.json({});
  });
  async function send(name, method) {
    const nextUrl = new URL("http://127.0.0.1/api/v1/advanced/" + name);
    const headers = { "X-PingAI": "workspace", host: "127.0.0.1" };
    const request = new Request(nextUrl, { method, headers });
    return (await route[method](Object.assign(request, { nextUrl }))).status;
  }
  for (const name of ["preview", "confirm", "cancel", "list"]) {
    for (const method of ["GET", "POST", "DELETE"]) {
      assert.equal(
        await send(name, method),
        method === (name === "list" ? "GET" : "POST") ? 200 : 405,
      );
    }
  }
  assert.equal(await send("confirm/all", "POST"), 404);
  assert.equal(calls.length, 4);
});
