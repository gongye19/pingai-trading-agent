import test from "node:test";
import assert from "node:assert/strict";
import { appendDeliveries, markSignalsRead, signalTarget, triggered } from "../lib/signal-inbox.ts";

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
