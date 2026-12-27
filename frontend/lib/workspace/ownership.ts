import type { Session } from "../chat/sessions";
import type { Studio, Trial } from "../local/studio";

// With an account, the server owns Workspace chats and historical experiments.
// Everything else stays in this browser. Every load, save, sync and reset uses this split.
export type ServerPart = {
  sessions?: Session[];
  activeSession?: string | null;
  trials?: Trial[];
};
export const serverSession = (s: Session) => s.scope.entry === "workspace";

export function serverPart(data: Studio) {
  const sessions = (data.sessions ?? []).filter(serverSession);
  return {
    sessions,
    activeSession: sessions.some((s) => s.id === data.activeSession) ? data.activeSession! : null,
    trials: data.trials.filter((t) => t.remote),
  };
}

export function localPart(data: Studio): Studio {
  return {
    ...data,
    sessions: data.sessions?.filter((s) => !serverSession(s)),
    trials: data.trials.filter((t) => !t.remote),
  };
}

export function withServer(local: Studio, server: ServerPart): Studio {
  return {
    ...local,
    sessions: [...(server.sessions ?? []), ...(local.sessions ?? []).filter((s) => !serverSession(s))],
    activeSession: server.activeSession ?? undefined,
    trials: [...(server.trials ?? []), ...local.trials.filter((t) => !t.remote)],
  };
}
