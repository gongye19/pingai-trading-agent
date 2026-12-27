import assert from "node:assert/strict";
import { test } from "node:test";
import {
  signalLabel,
  signalMove,
  monitorContent,
  monitorName,
  signalStart,
  notificationKind,
  monitorPage,
  monitorTarget,
  monitorGroups,
  monitorUnread,
  signalUpdates,
} from "../../lib/signals/monitors.ts";

const alert = {
  id: "nvda",
  kind: "alert",
  state: "active",
  spec: { symbol: "NVDA", direction: "below", threshold: 5, basis: "utc_open" },
};
const order = { ...alert, id: "buy", spec: { ...alert.spec, side: "buy", usd: 50 } };
const task = { id: "report", kind: "task", state: "paused", spec: { query: "NVDA news" } };
const expired = { ...alert, id: "old", state: "expired", spec: { ...alert.spec, side: null } };
const sold = {
  ...order,
  id: "sold",
  state: "completed",
  spec: { ...order.spec, side: "sell", reduce: true },
};
const draft = { ...order, id: "draft", state: "draft" };
const items = [
  task,
  expired,
  alert,
  order,
  sold,
  draft,
  { ...alert, id: "idea", kind: "idea" },
  { ...order, id: "strategy", kind: "strategy" },
];

test("NVDA down 5% notifications and scheduled research belong to Signals, only order alerts to Tracking", () => {
  const signals = monitorGroups(items, "signals", " NVDA ");
  assert.deepEqual(signals, {
    all: [alert, task, expired],
    active: [alert],
    paused: [task],
    ended: [expired],
  });
  assert.deepEqual(monitorGroups(items, "tracking", ""), {
    all: [order, sold],
    active: [order],
    paused: [],
    ended: [sold],
  });
  assert.deepEqual(monitorGroups(items, "signals", "5%").all, [alert, expired]);
  assert.deepEqual(monitorGroups(items, "tracking", "news").all, []);
  assert.equal(monitorPage({ ...task, spec: { side: "buy" } }), "signals");
  assert.equal(monitorPage({ ...alert, spec: { usd: 50 } }), "signals");
});

test("old links resolve via saved side regardless of state, never by symbol or an unrelated record", () => {
  for (const item of [alert, expired, order, sold, task]) {
    assert.equal(
      monitorTarget(items, item.kind, item.id),
      item === order || item === sold ? "tracking" : "signals",
    );
  }
  for (const id of ["missing", "draft", "strategy", "idea", "report"])
    assert.equal(monitorTarget(items, "alert", id), undefined);
});

test("sidebar splits known unread events, overview keeps delivered signals after reading, bell input is unchanged", () => {
  const events = [...items, { ...alert, id: "missing" }].map(({ kind, id }, i) => ({
    ref: id,
    kind,
    unread: !["old", "sold"].includes(id),
    created: new Date(i * 1000).toISOString(),
    detail: { price: "123" },
  }));
  events.push({ ...events[0], unread: false, detail: {} });
  assert.deepEqual(monitorUnread(items, events), { signals: 2, tracking: 1 });
  assert.deepEqual(
    signalUpdates(items, events).map((e) => e.ref),
    ["report", "old", "nvda", "report"],
  );
  assert.equal(events.length, 10);
  assert.equal(events[0].ref, "report");
});

test("qualified tickers stay distinct and the original code is retained", () => {
  for (const market of ["xyz", "abc"]) {
    const symbol = market + ":NVDA";
    const item = { ...alert, spec: { ...alert.spec, symbol } };
    assert.deepEqual(signalLabel(item, symbol + " ≤ $200"), {
      title: "NVDA ≤ $200",
      market: market + " · Testnet",
      symbol,
    });
    assert.equal(item.spec.symbol, symbol);
  }
  assert.deepEqual(signalLabel(alert, "NVDA ≤ $200"), { title: "NVDA ≤ $200" });
  assert.deepEqual(signalLabel(task, "xyz:NVDA news"), { title: "xyz:NVDA news" });
});

test("a start requires recorded evidence, never due, update, resume or another item's timestamp", () => {
  const created = "2026-11-25T12:00:00Z";
  const item = { ...alert, result: {}, due: created, updated: created };
  const start = { kind: "alert", ref: item.id, title: "Started from chat", created };
  assert.equal(
    signalStart(item, [
      { ...start, ref: "other" },
      { ...start, title: "resume" },
    ]),
    undefined,
  );
  assert.equal(signalStart(item, [start]), created);
  assert.equal(signalStart({ ...item, result: { activeSince: created } }, []), created);
});

test("the server's first start survives a truncated audit and subsequent transitions", () => {
  const startedAt = "2026-12-01T00:00:00+08:00";
  const item = { ...task, startedAt, created: "2026-11-30T20:00:00Z", result: {} };
  assert.equal(signalStart(item, []), startedAt);
  assert.equal(signalStart({ ...item, startedAt: null }, []), undefined);
});

test("notification sources remain distinct and conditional receipts count toward Tracking", () => {
  const receipt = {
    kind: "trade",
    ref: "order-id",
    detail: { alert: "buy", status: "partial" },
    unread: true,
  };
  assert.equal(notificationKind(items, receipt), "conditional");
  assert.equal(notificationKind(items, { ...receipt, detail: { strategy: "s" } }), "automatic");
  assert.equal(notificationKind(items, { ...receipt, detail: {} }), "direct");
  assert.equal(
    notificationKind(items, {
      ...receipt,
      kind: "strategy",
      detail: { executionMode: "simulation" },
    }),
    "simulation",
  );
  assert.deepEqual(monitorUnread(items, [receipt, { ...receipt, unread: false }]), {
    tracking: 1,
    signals: 0,
  });
  assert.deepEqual(signalUpdates(items, [receipt]), []);
});

test("only the same live signal revision can move between Running and Paused", () => {
  const start = { ...alert, revision: 3 };
  assert.equal(signalMove(start, { ...start }, "paused"), "pause");
  assert.equal(signalMove(task, task, "active"), "resume");
  for (const current of [
    undefined,
    { ...start, revision: 4 },
    { ...start, state: "paused" },
    expired,
    order,
    task,
  ])
    assert.equal(signalMove(start, current, "paused"), undefined);
  assert.equal(signalMove(start, start, "active"), undefined);
  assert.equal(signalMove(order, order, "paused"), undefined);
  assert.equal(signalMove(expired, expired, "active"), undefined);
});
const en = (a) => a,
  zh = (_, b) => b;
test("signal names are compact and full query, ticker and trigger are available in Content", () => {
  const long = { ...task, spec: { query: "Quarterly earnings ".repeat(5) + "NVDA" } };
  assert.ok(monitorName(long, en).length <= 36);
  assert.ok(monitorContent(long, en).includes(long.spec.query));
  const market = { ...alert, spec: { ...alert.spec, symbol: "xyz:NVDA" } };
  assert.equal(monitorName(market, en), "NVDA ↓ 5% vs UTC open");
  assert.match(monitorContent(market, zh), /xyz:NVDA 较 UTC 开盘价下跌至少 5% 时提醒/);
  assert.match(
    monitorContent({ ...market, spec: { ...market.spec, basis: "price", direction: "above" } }, en),
    /xyz:NVDA is at or above \$5/,
  );
});

test("tracking retains the exact market, unit and direction in both languages", () => {
  const track = {
    ...order,
    spec: { ...order.spec, symbol: "xyz:NVDA", usd: undefined, quantity: "0.00340" },
  };
  assert.match(monitorName(track, zh), /买入 xyz:NVDA ↓ 5%/);
  assert.match(
    monitorContent(track, en),
    /falls at least 5% from the UTC open, try to buy 0.00340 xyz:NVDA on Testnet/,
  );
  assert.match(monitorContent(sold, zh), /尝试卖出 \$50/);
});
