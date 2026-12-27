import test from "node:test";
import assert from "node:assert/strict";
import { appendDeliveries, markSignalsRead, signalTarget, triggered } from "../../lib/signals/signal-inbox.ts";

test("deliver each notification once and leave activity read state alone", () => {
  const activity = { id: "activity", seen: false },
    task = { id: "feed:j-run-81", signalRef: "j", seen: false },
    alert = { id: "feed:alert-a", signalRef: "a", seen: false };
  const events = appendDeliveries([activity], [task, alert, alert]);
  assert.equal(events.length, 3);
  assert.equal(appendDeliveries(events, [task]), events);
  assert.deepEqual(
    markSignalsRead(events, alert.id).map((e) => e.seen),
    [false, true, false],
  );
  assert.deepEqual(
    markSignalsRead(events).map((e) => e.seen),
    [true, true, false],
  );
  assert.equal(appendDeliveries(markSignalsRead(events), [alert])[1].seen, true);
  assert.deepEqual(
    signalTarget(task, [{ id: "j", reports: [{ createdAt: 92 }, { createdAt: 81 }] }], []),
    { id: "j", tab: "tasks", run: 1 },
  );
  assert.deepEqual(signalTarget(alert, [], [{ id: "a" }]), { id: "a", tab: "alerts" });
  assert.equal(signalTarget(task, [], []), undefined);
});
test("only active alerts at or past the directional threshold trigger", () => {
  const signal = { direction: "drops", pct: 3, active: true };
  assert(triggered(signal, -3));
  assert(!triggered(signal, 3));
  assert(!triggered({ ...signal, active: false }, -4));
  assert(triggered({ ...signal, direction: "rises" }, 3));
  assert(!triggered({ ...signal, direction: "rises" }, 2.99));
});

test("notifications retain read events of all kinds in time order across sources", async () => {
  const { notifications } = await import("../../lib/signals/signal-inbox.ts");
  const remote = [
    { id: 2, kind: "trade", created: "2026-12-26T20:00:00Z", unread: false },
    { id: 1, kind: "idea", created: "2026-12-27T06:00:00+08:00", unread: true },
  ];
  const local = [{ id: "feed:alert-mine", signalRef: "mine", time: "2026-12-26T21:00:00Z" }];
  const list = notifications(remote, markSignalsRead(local));
  assert.deepEqual(
    list.map((e) => e.remote?.id ?? e.item.id),
    [1, "feed:alert-mine", 2],
  );
  assert.equal(list[1].item.seen, true);
  assert.equal(
    notifications(
      remote.map((e) => ({ ...e, unread: false })),
      local,
    ).length,
    3,
  );
});

test("seeded schedules, price examples and unrelated activity never populate the inbox", async () => {
  const { notifications, browserDeliveries } = await import("../../lib/signals/signal-inbox.ts");
  const old = [
    "n",
    "a",
    "m",
    "b",
    "e",
    "s",
    "briefing",
    "trends",
    "crypto-briefing",
    "crypto-trends",
    "sample-BTC",
  ].map((signalRef) => ({ signalRef, id: "feed:" + signalRef + "-run-0", seen: false }));
  old.push(
    { id: "feed:user-sample-1", signalRef: "user" },
    { id: "feed:x", signalRef: "x", sample: true },
    { id: "other", signalRef: "user" },
  );
  assert.deepEqual(notifications([], old), []);
  assert.deepEqual(browserDeliveries(old), []);
});

test("Tracking hides the actual seeded prices, even alongside a user alert or a deep link", async () => {
  const { stockExample } = await import("../../lib/local/stocks.ts");
  const { cryptoExample } = await import("../../lib/local/demo.ts");
  const { localPreviews } = await import("../../lib/signals/signal-inbox.ts");
  const signals = [...stockExample.signals, ...cryptoExample.signals];
  const data = { signals, jobs: [] };
  assert.deepEqual(localPreviews(data, "").signals, []);
  const mine = { ...signals[0], id: "my-alert", active: false };
  const mixed = { ...data, signals: [...signals, mine] };
  assert.deepEqual(localPreviews(mixed, "").signals, [mine]);
  for (const price of signals) {
    assert.deepEqual(localPreviews(mixed, price.id).signals, [price, mine]);
    assert.deepEqual(localPreviews(data, price.id).signals, [price]);
  }
  assert.deepEqual(localPreviews(mixed, "").signals, [mine]);
  assert.equal(mixed.signals.length, signals.length + 1);
});

test("Signals keeps edited schedules and only reveals the example explicitly opened", async () => {
  const { localPreviews } = await import("../../lib/signals/signal-inbox.ts");
  const jobs = [
    { id: "trends", version: 1 },
    { id: "briefing", version: 1 },
    { id: "crypto-trends", version: 2 },
    { id: "mine", version: 1 },
  ];
  assert.deepEqual(localPreviews({ jobs, signals: [] }, "").jobs, jobs.slice(2));
  assert.deepEqual(localPreviews({ jobs, signals: [] }, "briefing").jobs, jobs.slice(1));
});
