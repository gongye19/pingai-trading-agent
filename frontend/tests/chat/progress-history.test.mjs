import assert from "node:assert/strict";
import { register } from "node:module";
import { test } from "node:test";
import { createPreview, restoreChatTurn } from "../../lib/chat/sessions.ts";

register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s, c, next) { return next(s.startsWith(".") && !s.endsWith(".ts") ? s + ".ts" : s, c); }',
    ),
  import.meta.url,
);
const { askModel } = await import("../../lib/api/research.ts");

const secret = "fixture-only-private-942";
const price = (step, status, detail) => ({ step, action: "check_price", status, detail });
const candles = { step: 2, action: "read_candles", symbol: "xyz:NVDA" };
const history = {
  question: "Compare prices",
  answer: "Finished",
  durationMs: 2100,
  steps: [
    { ...price(1, "done", { price: "201.50" }), symbol: "ETH" },
    { ...candles, status: "done", detail: { interval: "1h", bars: 24, count: 23, price: "200" } },
    { step: 3, action: "check_price", status: "failed", symbol: "ETH" },
  ],
};

test("out-of-order progress keeps repeated calls separate and merges details by step", async (t) => {
  const live = createPreview();
  const lines = [
    { ...price(1, "start"), symbol: "ETH" },
    { ...candles, status: "start", detail: { interval: "1h", bars: 24, query: secret } },
    { ...price(3, "start"), symbol: "ETH" },
    { ...price(3, "failed"), error: secret },
    { step: 2, action: "read_candles", status: "done", detail: { count: 23, price: "200", raw: secret } },
    price(1, "done", { price: "201.50", address: secret }),
  ].map((e) => JSON.stringify({ type: "progress", ...e }));
  lines.push(JSON.stringify({ type: "done", reply: { answer: history.answer, sources: [], actions: [] } }));
  t.mock.method(globalThis, "fetch", async () =>
    new Response(lines.join("\n"), { headers: { "Content-Type": "application/x-ndjson" } }),
  );
  const states = [];
  const reply = await askModel({ id: "one" }, history.question, live.append, (event) => {
    live.progress(event);
    states.push(structuredClone(live.steps()));
  });
  assert.equal(reply.answer, history.answer);
  assert.deepEqual(states[3].map((s) => s.status), ["start", "start", "failed"]);
  assert.equal(live.latest().step, 1);
  assert.ok(!JSON.stringify(states).includes(secret));
  assert.deepEqual(JSON.parse(JSON.stringify(live.steps())), history.steps);
});

test("reloaded step history retains public facts and drops arbitrary provider fields", () => {
  const saved = structuredClone(history);
  saved.steps[0].detail.address = secret;
  saved.steps[1].raw = secret;
  saved.steps[1].detail.query = secret;
  saved.steps[2].detail = { error: secret };
  const turn = restoreChatTurn(saved);
  assert.ok(!JSON.stringify(turn.steps).includes(secret));
  assert.deepEqual(JSON.parse(JSON.stringify(turn.steps)), history.steps);
  assert.equal(turn.durationMs, history.durationMs);
});

test("older stage-only and interrupted turns remain distinguishable after reload", () => {
  const steps = [{ stage: "market", status: "done" }];
  const saved = { ...history, steps };
  assert.deepEqual(restoreChatTurn(saved).steps, steps);
  const lost = restoreChatTurn({ ...saved, pending: "old" });
  assert.ok(lost.error && !lost.pending && !lost.retryable);
  assert.deepEqual(lost.steps, steps);
});

test("only allowlisted explanations survive a stream and a reload", async (t) => {
  const events = ["budget", "invalid", "limited", "unavailable", "data_issue", secret].map(
    (reason, i) => ({type: "progress", action: "compute", step: i+1, status:"failed",
      reason, detail: { error: secret }})
  );
  events.push({ ...events[0], step: 7, status: "done" });
  const reply = { answer:"ok", actions:[], sources:[], model:"fixture" };
  const body = [...events, { type:"done", reply }].map(e => JSON.stringify(e)).join("\n");
  t.mock.method(globalThis, "fetch", async () =>
    new Response(body, { headers: {"Content-Type":"application/x-ndjson"} }));
  const preview = createPreview();
  await askModel({id:"test"}, "check", undefined, preview.progress);
  for (const steps of [events, preview.steps()]) {
    const restored = restoreChatTurn({ ...history, steps });
    assert.deepEqual(restored.steps.map(s => s.reason),
      ["budget", "invalid", "limited", "unavailable", "data_issue", undefined, undefined]);
    assert.ok(!JSON.stringify(restored).includes(secret));
  }
});

test("price steps preserve only known providers and Yahoo fallback codes in history", () => {
  const steps = [
    price(1, "done", { venue: "alpha-vantage", price: "200.1", fallbackReason: "limit" }),
    { step: 2, action: "read_price_history", status: "done", detail: { venue: "yahoo", fallbackReason: "incomplete" } },
    price(3, "done", { venue: secret, fallbackReason: secret }),
    price(4, "done", { venue: "yahoo", fallbackReason: secret }),
    price(5, "failed", { venue: "alpha-vantage" }),
  ];
  const restored = restoreChatTurn({ ...history, steps });
  assert.deepEqual(restored.steps.map((s) => s.detail), [
    { venue: "alpha-vantage", price: "200.1" },
    { venue: "yahoo", fallbackReason: "incomplete" },
    undefined, { venue: "yahoo" }, undefined,
  ]);
});

test("stream and history keep public quote types and market times without raw upstream text", async (t) => {
  const delayed = { venue: "alpha-vantage", priceType: "delayed", tradingDay: "2026-12-24" };
  const close = { venue: "alpha-vantage", priceType: "close", asOf: "2026-12-24T16:00:00-05:00" };
  const events = [
    price(1, "done", delayed),
    price(2, "done", close),
    price(3, "done", { venue: "yahoo", priceType: "latest", asOf: secret, fallbackReason: "split" }),
    price(4, "done", { venue: "alpha-vantage", priceType: secret, asOf: "2026-12-24T20:45:00" }),
    price(5, "failed", delayed),
    { step: 6, action: "read_price_history", status: "done",
      detail: { venue: "yahoo", priceType: "close", fallbackReason: "incomplete" } },
  ];
  const lines = events.map(e => JSON.stringify({ type: "progress", ...e }));
  lines.push(JSON.stringify({ type: "done", reply: { answer: "ok", sources: [], actions: [] } }));
  t.mock.method(globalThis, "fetch", async () => new Response(lines.join("\n"), {
    headers: { "Content-Type": "application/x-ndjson" },
  }));
  const preview = createPreview();
  await askModel({ id: "test" }, "check", undefined, preview.progress);
  for (const steps of [preview.steps(), restoreChatTurn({ ...history, steps: events }).steps]) {
    assert.deepEqual(steps.map(s => s.detail), [delayed, close,
      { venue: "yahoo", priceType: "latest", fallbackReason: "split" },
      { venue: "alpha-vantage" }, undefined,
      { venue: "yahoo", priceType: "close", fallbackReason: "incomplete" }]);
  }
});
