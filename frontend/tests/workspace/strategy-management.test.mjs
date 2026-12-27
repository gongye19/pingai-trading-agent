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
const { managementBoard, ledgerNet } = await import("../../lib/strategies/strategy-board.ts");
const { checkedParameters, askAdvisor } = await import("../../lib/api/strategy-advice.ts");
const { setWorkspace } = await import("../../lib/api/research.ts");

test("management separates backtest, Testnet and simulation results including unpriced and archived strategies", () => {
  const live = {
    spec: { executionMode: "testnet" },
    testnet: { net: "-0.02" },
    result: { net: "500" },
  };
  const simulated = {
    spec: { executionMode: "simulation" },
    testnet: { net: "50" },
    result: { net: "-11" },
  };
  const unknown = {
    spec: { executionMode: "testnet" },
    testnet: { net: null },
    result: { net: "120" },
  };
  const legacy = { spec: {}, result: { net: "10" } };
  const positive = { result: { net: 12 } },
    flat = { result: { net: 0 } };
  const board = {
    experiments: [positive, flat],
    current: [live, simulated, legacy, unknown],
    archived: [simulated, live],
  };
  assert.deepEqual(managementBoard(board, "testnet", "profit"), {
    experiments: [positive],
    current: [],
    archived: [],
  });
  assert.deepEqual(managementBoard(board, "testnet", "loss"), {
    experiments: [],
    current: [live],
    archived: [live],
  });
  assert.deepEqual(managementBoard(board, "simulation", "all"), {
    experiments: [positive, flat],
    current: [simulated],
    archived: [simulated],
  });
  assert.deepEqual(managementBoard(board, "legacy", "all").current, [legacy]);
  assert.equal(ledgerNet(unknown), undefined);
  assert.equal(ledgerNet(legacy), undefined);
});

const complete = {
  rulesConfirmed: true,
  durationConfirmed: true,
  executionMode: "simulation",
  capital: 1000,
  usd: 25,
};
test("review requires explicit choices, continued tracking and a valid budget", () => {
  assert.deepEqual(checkedParameters(complete), {
    executionMode: "simulation",
    capital: 1000,
    usd: 25,
  });
  for (const patch of [
    { rulesConfirmed: false },
    { durationConfirmed: false },
    { executionMode: null },
    { capital: null },
    { usd: null },
    { usd: 0 },
    { usd: 11.001 },
    { usd: 1001 },
    { executionMode: "testnet", usd: 9.99 },
    { executionMode: "testnet", usd: 1001, capital: 2000 },
  ]) {
    assert.equal(checkedParameters({ ...complete, ...patch }), undefined);
  }
});

test("only explicit AI verification with complete answers can unlock review; never prepares or starts automatically", async (t) => {
  setWorkspace("studio");
  const history = Array.from({ length: 12 }, (_, i) => ({
    question: String(i),
    answer: "Details",
  }));
  const calls = [];
  let next = { answer: "Check the amount", status: "clarify", missing: ["usd"] };
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/v1/strategy/advice");
    assert.equal(options.headers["X-Workspace-Id"], "studio");
    calls.push(JSON.parse(options.body));
    return Response.json(next);
  });
  const ask = (verify = false, answers = complete) =>
    askAdvisor("experiment", "en", history, "Check", answers, verify);
  assert.equal((await ask()).status, "clarify");
  assert.deepEqual(calls[0].history, history.slice(-8));
  assert.equal(calls[0].reviewRequested, undefined);
  next = { answer: "Ready", status: "ready", missing: [] };
  await assert.rejects(ask());
  await assert.rejects(ask(true, { ...complete, rulesConfirmed: false }));
  assert.equal((await ask(true)).status, "ready");
  assert.equal(calls.at(-1).reviewRequested, true);
  next.missing = ["duration"];
  await assert.rejects(ask(true));
  next = { answer: "Change rule", status: "retest", missing: [] };
  assert.equal((await ask()).status, "retest");
  assert.equal(calls.length, 6);
});
