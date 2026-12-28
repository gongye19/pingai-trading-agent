import { research, setWorkspace } from "../api/research";
import { withoutReports } from "../chat/report-facts";
import { serverPart, withServer, type ServerPart } from "./ownership";
import type { Studio } from "../local/studio";

export type Identity = {
  publicSite?: boolean;
  enabled: boolean;
  id?: string;
  username?: string | null;
};
type Snapshot = ServerPart & { version: number };
export type AccountData = Identity & { history?: Snapshot; legacy?: boolean };
let verified: Promise<Identity> | undefined;
let startup: Promise<AccountData> | undefined;
let version = 0,
  previous = "",
  queue = Promise.resolve(),
  conflict = false,
  retry: ReturnType<typeof setTimeout> | undefined;
export function bootstrap(publicSite = false, onVerified?: (account: Identity) => void) {
  verified ??= (async () => {
    const account = await research<Identity>("identity", "POST");
    if (
      publicSite &&
      (account.enabled !== true || !account.id || !/^[\w-]{1,80}$/.test(account.id))
    )
      throw new Error("Guest unavailable");
    if (!account.enabled) return account;
    setWorkspace(account.id);
    return account;
  })();
  // Operations can start once the owner is known. Only mount writers after history loads.
  if (onVerified) void verified.then(onVerified, () => {});
  return (startup ??= (async () => {
    const account = await verified!;
    if (!account.enabled) return account;
    const history = await research<Snapshot>("sessions");
    version = history.version;
    // Public visitors never inherit the local demo or a previous guest's archives.
    if (publicSite) return { ...account, publicSite: true, history, legacy: false };
    let legacy = false;
    try {
      const key = "pingai-first-workspace";
      if (!localStorage.getItem(key) && !account.username) localStorage.setItem(key, account.id!);
      legacy = localStorage.getItem(key) === account.id;
    } catch {}
    return { ...account, history, legacy };
  })());
}

// Later saves descend from the snapshot the page shows. A remount that reuses an older
// snapshot must get a 409 on its next save, not overwrite newer chats with the old ones.
export function hydrate(stored: Studio, history: Snapshot) {
  const current = version === history.version;
  version = history.version;
  const data = withServer(stored, history);
  previous = current ? JSON.stringify(sessionPayload(data)) : "";
  return data;
}

function sessionPayload(data: Studio) {
  const part = serverPart(data);
  return { ...part, trials: withoutReports(part.trials) };
}

export function syncSessions(data: Studio, onError: (failed: boolean) => void) {
  const state = sessionPayload(data);
  const next = JSON.stringify(state);
  if (next === previous || conflict) return;
  previous = next;
  clearTimeout(retry);
  queue = queue.then(async () => {
    // A newer snapshot is already queued and contains everything in this one.
    if (conflict || previous !== next) return;
    try {
      const saved = await research<Snapshot>("sessions", "POST", { version, ...state });
      version = saved.version;
      onError(false);
    } catch (e) {
      // A version conflict is permanent for this snapshot. A temporary loss of
      // authentication can recover on the next edit, still bound to the same owner.
      conflict = e instanceof Error && e.message === "409";
      onError(true);
      if (conflict || previous !== next || (e instanceof Error && e.message === "401")) return;
      // Transient failures retry the same snapshot instead of waiting for the next edit.
      previous = "";
      retry = setTimeout(() => syncSessions(data, onError), 5000);
    }
  });
}
export function flushSessions() {
  return queue;
}
