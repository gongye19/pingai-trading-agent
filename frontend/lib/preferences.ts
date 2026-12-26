import type { Market } from "./demo";
import type { Studio } from "./studio";

export type Preferences = { interest: Market | "both"; language: "en" | "zh-CN" };
export const preferenceKey = "pingai-preferences-v1";
export const workspaceKey = "pingai-workspace-v1";
export const defaults: Preferences = { interest: "stocks", language: "en" };

export function preferences(value: unknown): Preferences {
  const p = value as Partial<Preferences> | null;
  return {
    interest: p?.interest === "both" || p?.interest === "crypto" ? p.interest : "stocks",
    language: p?.language === "zh-CN" ? "zh-CN" : "en",
  };
}

export function followed(interest: Preferences["interest"]): Market[] {
  return interest === "both" ? ["stocks", "crypto"] : [interest];
}

// Interleave the two independent histories without inventing timestamps for old demo records.
function merge<T>(a: T[], b: T[]): T[] {
  return Array.from({ length: Math.max(a.length, b.length) }, (_, i) => [
    ...a.slice(i, i + 1),
    ...b.slice(i, i + 1),
  ]).flat();
}

export function combine(stocks: Studio, crypto: Studio): Studio {
  // Both legacy stores used identical IDs for the built-in jobs and draft.
  const jobIds = new Set(stocks.jobs.map((j) => j.id));
  const trialIds = new Set(stocks.trials.map((t) => t.id));
  const ref = (id: string | undefined) => (id && trialIds.has(id) ? "crypto-" + id : id);
  const tagged = (s: Studio, market: Market) => ({
    jobs: s.jobs.map((j) => ({ ...j, market })),
    events: s.events.map((e) => ({ ...e, market })),
  });
  const left = tagged(stocks, "stocks"),
    right = tagged(crypto, "crypto");
  return {
    jobs: merge(
      left.jobs,
      right.jobs.map((j) => ({ ...j, id: jobIds.has(j.id) ? "crypto-" + j.id : j.id })),
    ),
    trials: merge(
      stocks.trials,
      crypto.trials.map((t) => ({ ...t, id: ref(t.id)!, parent: ref(t.parent) })),
    ),
    strategies: merge(
      stocks.strategies,
      crypto.strategies.map((s) => ({ ...s, trialId: ref(s.trialId) })),
    ),
    events: merge(left.events, right.events),
    signals: merge(stocks.signals, crypto.signals),
    notes: merge(stocks.notes, crypto.notes),
    watch: merge(stocks.watch, crypto.watch),
    deployments: [...stocks.deployments, ...crypto.deployments],
    read: stocks.read && crypto.read,
  };
}
