import type { WorkEvent } from "../api/operations";
import type { Item, Signal } from "../local/demo";
import type { Job, Studio } from "../local/studio";

export function triggered(signal: Signal, change: number) {
  return (
    signal.active && (signal.direction === "rises" ? change >= signal.pct : change <= -signal.pct)
  );
}

export function markSignalsRead(events: Item[], id?: string) {
  return events.map((e) =>
    e.id.startsWith("feed:") && (!id || e.id === id) && !e.seen ? { ...e, seen: true } : e,
  );
}

// A task may have run again since delivery. Keep the original run number.
export function signalTarget(event: Item, jobs: Job[], signals: Signal[]) {
  const ref = event.signalRef;
  if (!ref) return;
  if (signals.some((s) => s.id === ref)) return { id: ref, tab: "alerts" as const };
  const job = jobs.find((j) => j.id === ref);
  if (!job) return;
  const index = job.reports.findIndex(
    (report, i) => event.id === "feed:" + ref + "-run-" + (report.createdAt ?? i),
  );
  if (index < 0) return;
  return { id: ref, tab: "tasks" as const, run: job.reports.length - index };
}

export function appendDeliveries(events: Item[], arrivals: Item[]) {
  const known = new Set(events.map((e) => e.id));
  const fresh = arrivals.filter((e) => {
    if (known.has(e.id)) return false;
    known.add(e.id);
    return true;
  });
  return fresh.length ? [...fresh, ...events] : events;
}

// Older browser stores also contain deliveries from the built-in schedules and price alerts (demo.ts and stocks.ts).
const builtInSignals = new Set([
  "n", "a", "m", "b", "e", "s",
  "trends", "briefing", "crypto-trends", "crypto-briefing",
]);
export function userSignal(ref: string | undefined) {
  return !!ref && !ref.startsWith("sample-") && !builtInSignals.has(ref);
}

// Opening one example from a link must not reveal the rest of the sample workspace.
export function localPreviews(data: Pick<Studio, "jobs" | "signals">, focus: string) {
  return {
    signals: data.signals.filter((s) => userSignal(s.id) || s.id === focus),
    jobs: data.jobs.filter((j) => userSignal(j.id) || j.id === focus || j.version > 1),
  };
}

export function browserDeliveries(events: Item[]) {
  return events.filter(
    (e) =>
      e.id.startsWith("feed:") &&
      !e.sample &&
      !e.id.includes("-sample-") &&
      userSignal(e.signalRef),
  );
}

// A read changes the badge, never membership. The two sources have independent IDs.
export function notifications(events: WorkEvent[], local: Item[]) {
  return [
    ...events.map((remote) => ({ remote, time: remote.created })),
    ...browserDeliveries(local).map((item) => ({ item, time: item.time })),
  ].sort((a, b) => Date.parse(b.time) - Date.parse(a.time));
}
