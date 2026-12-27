import type { Market } from "../local/demo";
import type { Studio } from "../local/studio";

// Only a public address is kept. The AI model is configured on the server, and the
// browser never stores keys or a signing option. Older drafts may carry more fields.
export type Connections = { address: string };
export const emptyConnections: Connections = { address: "" };
export const publicAddress = (s: string) => /^0x[0-9a-f]{40}$/i.test(s);
export function connectionSettings(input?: Partial<Connections>): Connections {
  const address = input?.address;
  return { address: typeof address === "string" && publicAddress(address) ? address : "" };
}

export type Preferences = {
  displayName?: string;
  avatar?: string;
  connections?: Connections;
  interest: Market | "both";
  language: "en" | "zh-CN";
};
export const preferenceKey = "pingai-preferences-v1";
export const workspaceKey = "pingai-workspace-v1";
export const defaults: Preferences = { interest: "stocks", language: "en" };

export function preferences(value: unknown): Preferences {
  const p = value as Partial<Preferences> | null;
  return {
    ...(typeof p?.displayName === "string" && p.displayName.trim()
      ? { displayName: p.displayName.trim().slice(0, 32) }
      : {}),
    ...(typeof p?.avatar === "string" &&
    p.avatar.length < 100000 &&
    /^data:image\/jpeg;base64,[a-z0-9+/]+=*$/i.test(p.avatar)
      ? { avatar: p.avatar }
      : {}),
    ...(p?.connections ? { connections: connectionSettings(p.connections) } : {}),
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
  // Pre-account stores kept one read flag per market instead of one per event.
  const tagged = (s: Studio & { read?: boolean }, market: Market) => ({
    jobs: s.jobs.map((j) => ({ ...j, market })),
    events: s.events.map((e) => ({ ...e, market, seen: e.seen ?? s.read ?? false })),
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
  };
}

const settingsTabs = ["profile", "connections"] as const;
export type SettingsTab = (typeof settingsTabs)[number];
export function settingsTab(route: string): SettingsTab | undefined {
  if (["settings", "settings/workspace", "settings/memory"].includes(route)) return "profile";
  return settingsTabs.find((tab) => route === "settings/" + tab);
}
