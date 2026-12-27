import type { Market } from "./demo";
import type { Studio } from "./studio";

export const providers = ["OpenAI", "Anthropic", "Google", "Ollama", "OpenAI-compatible"] as const;
export type Connections = {
  provider: (typeof providers)[number] | "";
  model: string;
  address: string;
  testnet: boolean;
};
export const emptyConnections: Connections = { provider: "", model: "", address: "", testnet: false };
export const publicAddress = (s: string) => /^0x[0-9a-f]{40}$/i.test(s);
export const modelName = (s: string) =>
  /^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,79}$/.test(s) &&
  !/^(sk-|AIza|0x|[a-f0-9]{40})|[A-Za-z0-9]{36}/i.test(s);
export function connectionSettings(input?: Connections): Connections {
  const provider = input?.provider && providers.includes(input.provider) ? input.provider : "";
  const model =
    provider && typeof input?.model === "string" && modelName(input.model) ? input.model : "";
  const address =
    typeof input?.address === "string" && publicAddress(input.address) ? input.address : "";
  return { provider, model, address, testnet: !!address && input?.testnet === true };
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

const settingsTabs = ["profile", "memory", "connections", "workspace"] as const;
export type SettingsTab = (typeof settingsTabs)[number];
export function settingsTab(route: string): SettingsTab | undefined {
  if (route === "settings") return "profile";
  return settingsTabs.find((tab) => route === "settings/" + tab);
}
