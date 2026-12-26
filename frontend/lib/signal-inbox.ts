import type { Item, Signal } from "./demo";
import type { Job } from "./studio";

export function triggered(signal: Signal, change: number) {
  return signal.active && (signal.direction === "rises" ? change >= signal.pct : change <= -signal.pct);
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
