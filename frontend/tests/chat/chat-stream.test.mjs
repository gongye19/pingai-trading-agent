import assert from "node:assert/strict";
import { register } from "node:module";
import { test } from "node:test";
import { createPreview, preview, finishTurn, restoreChatTurn } from "../../lib/chat/sessions.ts";

register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s, c, next) { return next(s.startsWith(".") && !s.endsWith(".ts") ? s + ".ts" : s, c); }',
    ),
  import.meta.url,
);
const { askModel, stopChat, decideApproval, setWorkspace, undoMemory } =
  await import("../../lib/api/research.ts");

const session = { id: "conversation" };
const reply = {
  answer: "Final answer",
  actions: [],
  sources: [],
  model: "fixture",
  memorySaved: { id: "m", version: 2, kind: "preference", body: "中文" },
};
const done = JSON.stringify({ type: "done", reply });
const headers = { "Content-Type": "application/x-ndjson; charset=utf-8" };

test("chat decodes split Unicode, CRLF and multiple events without a trailing newline", async (t) => {
  setWorkspace("owner");
  const bytes = new TextEncoder().encode(
    '{"type":"delta","text":"中文🌐"}\r\n\n{"type":"delta","text":"!"}\n' + done,
  );
  const fetch = t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "/api/v1/chat");
    assert.equal(init.headers.Accept, "application/x-ndjson");
    assert.equal(init.headers["X-Workspace-Id"], "owner");
    const { request_id, ...question } = JSON.parse(init.body);
    assert.match(request_id, /^[a-f0-9-]{36}$/);
    assert.deepEqual(question, { session_id: session.id, question: "q" });
    return new Response(
      new ReadableStream({
        start(controller) {
          for (const byte of bytes.slice(0, 34)) controller.enqueue(Uint8Array.of(byte));
          controller.enqueue(bytes.slice(34));
          controller.close();
        },
      }),
      { headers },
    );
  });
  const parts = [];
  assert.deepEqual(await askModel(session, "q", (s) => parts.push(s)), reply);
  assert.deepEqual(parts, ["中文🌐", "!"]);
  assert.equal(fetch.mock.callCount(), 1);
});

test("approval streams deltas before done and posts exactly once", async (t) => {
  let stream;
  const body = new ReadableStream({
    start(controller) {
      stream = controller;
    },
  });
  const fetch = t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "/api/v1/chat/approve");
    assert.equal(init.headers.Accept, "application/x-ndjson");
    assert.deepEqual(JSON.parse(init.body), { run: "r", approve: false });
    return new Response(body, { headers });
  });
  const first = Promise.withResolvers();
  const result = decideApproval("r", false, first.resolve);
  const encoder = new TextEncoder();
  stream.enqueue(encoder.encode('{"type":"delta","text":"partial"}\n'));
  assert.equal(await first.promise, "partial");
  stream.enqueue(encoder.encode(done + "\n"));
  assert.deepEqual(await result, reply);
  assert.equal(fetch.mock.callCount(), 1);
});

test("legacy JSON reuses the same POST for both chat paths", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch", async () => Response.json(reply));
  assert.deepEqual(await askModel(session, "q"), reply);
  assert.deepEqual(await decideApproval("r", true), reply);
  assert.equal(fetch.mock.callCount(), 2);
});

test("stream errors and truncated replies fail without retrying the decision", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch");
  const bad = [
    ['{"type":"error","status":401,"detail":"upstream"}\n', { status: 502 }],
    ['{"type":"error","status":409,"detail":"expired"}\n', { status: 409, detail: "expired" }],
    ['{"type":"delta","text":"partial"}\n', { status: 502 }],
    ['{"type":"done","reply":{}}', { status: 502 }],
    ['{"type":"delta"', SyntaxError],
    ["", { status: 502 }],
  ];
  for (const [data, error] of bad) {
    fetch.mock.mockImplementation(async () => new Response(data, { headers }));
    await assert.rejects(decideApproval("r", true), error);
  }
  fetch.mock.mockImplementation(async () => Response.json({ detail: "denied" }, { status: 403 }));
  await assert.rejects(decideApproval("r", true), { status: 403, detail: "denied" });
  assert.equal(fetch.mock.callCount(), bad.length + 1);
});

test("preview text stays out of synced sessions and only the matching turn finishes", () => {
  const live = createPreview();
  const pending = { pending: "p", answer: "Thinking", [preview]: live };
  const other = { pending: "q" };
  let output;
  const unsubscribe = live.subscribe(() => {
    output = live.read();
  });
  live.append("not final");
  unsubscribe();
  assert.equal(output, "not final");
  assert.deepEqual(JSON.parse(JSON.stringify(pending)), { pending: "p", answer: "Thinking" });
  assert.deepEqual(finishTurn([pending, other], "p", reply), [reply, other]);
});

test("undo sends the saved version only and never overwrites a newer memory", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "/api/v1/memories/delete");
    assert.deepEqual(JSON.parse(init.body), { id: "m", version: 2 });
    return Response.json({ detail: "Version conflict" }, { status: 409 });
  });
  await assert.rejects(undoMemory(reply.memorySaved), { status: 409 });
  assert.equal(fetch.mock.callCount(), 1);
});

test("progress events expose only recognized step names and states, never provider text", async (t) => {
  const live = createPreview();
  const data = [
    { type: "progress", stage: "market", status: "start", text: "private" },
    { type: "progress", stage: "reasoning", status: "start" },
    { type: "progress", stage: "account", status: "unexpected" },
    { type: "delta", text: "answer" },
    { type: "progress", stage: "market", status: "done" },
    { type: "done", reply },
  ]
    .map((event) => JSON.stringify(event))
    .join("\n");
  t.mock.method(globalThis, "fetch", async () => new Response(data, { headers }));
  assert.deepEqual(await askModel(session, "q", live.append, live.progress), reply);
  assert.equal(live.read(), "answer");
  assert.deepEqual(live.steps(), [{ stage: "market", status: "done" }]);
});

test("tool steps pass only known actions, states and checked tickers", async (t) => {
  const live = createPreview();
  const step = (n, action, status, extra = {}) => ({
    type: "progress",
    step: n,
    action,
    status,
    ...extra,
  });
  const data = [
    { type: "progress", stage: "market", status: "start" },
    step(1, "check_price", "start", { symbol: "ETH", query: "private words" }),
    step(2, "read_testnet_account", "start"),
    step(3, "quote", "start"),
    step(4, "check_price", "thinking"),
    step("5", "check_price", "start"),
    step(6, "check_price", "start", { symbol: "a b" }),
    step(7, "start_idea_check", "start", { symbol: "BTC · ETH" }),
    step(1, "check_price", "done"),
    step(2, "read_testnet_account", "failed"),
    { type: "progress", stage: "market", status: "done" },
    { type: "delta", text: "answer" },
    { type: "done", reply },
  ]
    .map((event) => JSON.stringify(event))
    .join("\n");
  t.mock.method(globalThis, "fetch", async () => new Response(data, { headers }));
  assert.deepEqual(await askModel(session, "q", live.append, live.progress), reply);
  assert.deepEqual(live.steps(), [
    { stage: "market", status: "done" },
    { step: 1, action: "check_price", status: "done", symbol: "ETH" },
    { step: 2, action: "read_testnet_account", status: "failed" },
    // A ticker that fails the check is dropped; the action still shows.
    { step: 6, action: "check_price", status: "start" },
    {
      step: 7,
      action: "start_idea_check",
      status: "start",
      symbol: "BTC · ETH",
    },
  ]);
  assert.ok(!JSON.stringify(live.steps()).includes("private"));
  // The call that changed last, not the one that started last.
  assert.deepEqual(live.latest(), { step: 2, action: "read_testnet_account", status: "failed" });
});

test("compact result controls only offer the requested action on its current record", async () => {
  const { chatCommand } = await import("../../lib/chat/sessions.ts");
  for (const kind of ["task", "strategy", "alert"]) {
    for (const operation of ["run", "resume", "pause"]) {
      const action = { kind, id: "one", revision: 3, operation };
      const item = { ...action, state: operation === "resume" ? "paused" : "active" };
      assert.equal(chatCommand(action, item), operation);
      for (const patch of [
        { revision: 4 },
        { state: "cancelled" },
        { state: "draft" },
        { id: "another" },
        { kind: "idea" },
      ])
        assert.equal(chatCommand(action, { ...item, ...patch }), undefined);
      assert.equal(chatCommand({ ...action, operation: "start" }, item), undefined);
      assert.equal(chatCommand({ ...action, operation: undefined }, item), undefined);
    }
  }
});

test("aborting one live response cancels its reader and drops buffered deltas and done", async (t) => {
  const stop = new AbortController();
  const received = [];
  let request,
    cancelled = false;
  t.mock.method(globalThis, "fetch", async (_, init) => {
    request = init.signal;
    return new Response(
      new ReadableStream({
        start(controller) {
          controller.enqueue(
            new TextEncoder().encode(
              '{"type":"delta","text":"first"}\n{"type":"delta","text":"late"}\n' + done + "\n",
            ),
          );
        },
        cancel() {
          cancelled = true;
        },
      }),
      { headers },
    );
  });
  await assert.rejects(
    askModel(
      session,
      "q",
      (text) => {
        received.push(text);
        stop.abort();
      },
      undefined,
      { signal: stop.signal },
    ),
    { name: "AbortError" },
  );
  assert(request.aborted && cancelled);
  assert.deepEqual(received, ["first"]);
});

test("guidance sends only earlier questions as context and uses a separate request ID", async (t) => {
  const old = crypto.randomUUID(),
    next = crypto.randomUUID();
  const posted = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    posted.push([url, JSON.parse(init.body)]);
    return Response.json(
      url.endsWith("/stop") ? { stopped: false } : { ...reply, access: "address" },
    );
  });
  await stopChat(session.id, old);
  const answer = await askModel(session, "latest", undefined, undefined, {
    requestId: next,
    priorQuestions: ["first", "second"],
  });
  assert.equal(answer.access, "address");
  assert.deepEqual(posted, [
    ["/api/v1/chat/stop", { session_id: session.id, request_id: old }],
    [
      "/api/v1/chat",
      {
        session_id: session.id,
        request_id: next,
        question: "latest",
        prior_questions: ["first", "second"],
      },
    ],
  ]);
});

test("parallel calls merge only by step, retain precise fields and filter reloaded history", async (t) => {
  const live = createPreview();
  const candle = { type: "progress", action: "read_candles", symbol: "@107" };
  const data = [
    { ...candle, step: 2, status: "start", detail: { interval: "1h", bars: 24, query: "private" } },
    { ...candle, step: 1, status: "start", detail: { interval: "5m", bars: 20 } },
    {
      ...candle,
      step: 1,
      status: "done",
      detail: { count: 0, price: "private", matches: ["xyz:NVDA", "PURR/USDC", "private text", "private", "0x1234", "123"] },
    },
    {
      ...candle,
      step: 2,
      status: "done",
      detail: { count: 23, price: "201.500", address: "private" },
    },
    { ...candle, step: 1, status: "start" },
    { ...candle, step: 3, status: "failed", detail: { error: "private" } },
    { type: "done", reply },
  ]
    .map((x) => JSON.stringify(x))
    .join("\n");
  t.mock.method(globalThis, "fetch", async () => new Response(data, { headers }));
  await askModel(session, "q", live.append, live.progress);
  const rows = live.steps();
  assert.deepEqual(
    rows.map((x) => [x.step, x.status, x.symbol, x.detail]),
    [
      [2, "done", "@107", { interval: "1h", bars: 24, count: 23, price: "201.500" }],
      [
        1,
        "done",
        "@107",
        { interval: "5m", bars: 20, count: 0, matches: ["xyz:NVDA", "PURR/USDC"] },
      ],
      [3, "failed", "@107", undefined],
    ],
  );
  const turn = JSON.parse(JSON.stringify({ steps: rows }));
  turn.steps[0].detail.query = "private";
  turn.steps[1].detail.state = "private";
  turn.steps.push(null, { action: "private", step: 4, status: "done" });
  assert.deepEqual(restoreChatTurn(turn).steps, rows);
});

test("account counts, monitors, TWAP and background task progress use structured values", () => {
  const detail = {
    positions: 0,
    orders: 2,
    minutes: 10,
    intervalSeconds: 300,
    basis: "utc_open",
    direction: "below",
    threshold: "5.1",
    state: "running_in_background",
  };
  const step = { step: 1, action: "start_alert", status: "done" };
  const saved = restoreChatTurn({
    steps: [
      {
        ...step,
        symbol: "0x" + "1".repeat(40),
        detail: { ...detail, side: "private", count: -1, ask: "1e2", interval: "private" },
      },
    ],
  });
  assert.deepEqual(saved.steps, [{ ...step, detail }]);
});

test("deletion requires the exact reviewed task, category and revision, even for ended monitors", async () => {
 const {chatCommand}=await import("../../lib/chat/sessions.ts");
 const action={kind:"alert",id:"order",revision:2,operation:"delete",tracking:true};
 const item={kind:"alert",id:"order",revision:2,state:"paused",spec:{side:"buy"}};
 for(const state of ["paused","active","expired","cancelled","completed"])assert.equal(chatCommand(action,{...item,state}),"delete");
 for(const patch of [{kind:"task"},{id:"signal"},{state:"draft"},{state:"deleted"},{revision:3},{spec:{}}]) assert.equal(chatCommand(action,{...item,...patch}),undefined);
 assert.equal(chatCommand({...action,tracking:undefined},item),undefined);
 assert.equal(chatCommand({...action,tracking:false},{...item,spec:{}}),"delete");
 assert.equal(chatCommand({...action,kind:"task",tracking:false},{...item,kind:"task",spec:{}}),"delete");
});
