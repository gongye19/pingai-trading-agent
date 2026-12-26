import { research, setWorkspace } from "./research";
import type { Session } from "./sessions";
import type { Studio, Trial } from "./studio";

export type Identity = { enabled: boolean; id?: string; username?: string | null };
type Snapshot = { version: number; sessions?: Session[]; activeSession?: string; trials?: Trial[] };
export type AccountData = Identity & { history?: Snapshot; legacy?: boolean };
let startup: Promise<AccountData> | undefined;
let version = 0,
  previous = "",
  queue = Promise.resolve(),
  conflict = false;
export function bootstrap() {
  return (startup ??= (async () => {
    const account = await research<Identity>("identity", "POST");
    if (!account.enabled) return account;
    setWorkspace(account.id);
    const history = await research<Snapshot>("sessions");
    version = history.version;
    let legacy = false;
    try {
      const key = "pingai-first-workspace";
      if (!localStorage.getItem(key) && !account.username) localStorage.setItem(key, account.id!);
      legacy = localStorage.getItem(key) === account.id;
    } catch {}
    return { ...account, history, legacy };
  })());
}

export function syncSessions(data: Studio, onError: (failed: boolean) => void) {
  const sessions = (data.sessions ?? []).filter((s) => s.scope.entry === "workspace");
  const state = {
    sessions,
    activeSession: sessions.some((s) => s.id === data.activeSession) ? data.activeSession : null,
    trials: data.trials.filter((t) => t.remote),
  };
  const next = JSON.stringify(state);
  if (next === previous || conflict) return;
  previous = next;
  queue = queue.then(async () => {
    if (conflict) return;
    try {
      const saved = await research<Snapshot>("sessions", "POST", { version, ...state });
      version = saved.version;
      onError(false);
    } catch (e) {
      previous = "";
      conflict = e instanceof Error && ["409", "401"].includes(e.message);
      onError(true);
    }
  });
}
export function flushSessions() {
  return queue;
}
