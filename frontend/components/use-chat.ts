import { id, type Item } from "../lib/demo";
import { offlineReply } from "../lib/commands";
import { approvedContext } from "../lib/notebook";
import { respond, scopeName } from "../lib/chat";
import { appendTurn, sessionFacts, type Scope, type Session } from "../lib/sessions";
import { useText } from "./language";
import type { Studio } from "../lib/studio";
import type { useResearch } from "./use-research";

type Log = (
  title: string,
  detail: string,
  area: string,
  actor?: Item["actor"],
  values?: Partial<Studio>,
) => void;

export function useChat({
  data,
  log,
  ai,
  view,
  go,
  choose,
}: {
  data: Studio;
  log: Log;
  ai: ReturnType<typeof useResearch>;
  view: string;
  go: (to: string) => void;
  choose: (sessionId?: string) => void;
}) {
  const tr = useText();
  const sessions = data.sessions ?? [];
  const session = sessions.find((s) => s.id === data.activeSession);
  const linkedTrials = session ? data.trials.filter((t) => t.sessionId === session.id) : [];

  function ask(question: string, scope?: Scope) {
    if (!question) {
      choose();
      return;
    }
    const base: Session = (!scope && session) || {
      id: id(),
      title: "",
      turns: [],
      scope: scope ?? { entry: "workspace" },
    };
    const workspace = base.scope.entry === "workspace";
    const others = sessions.filter((s) => s.id !== base.id);
    if (workspace && ai.model) {
      if (base.turns.some((t) => t.pending)) return;
      const turn = {
        question,
        model: ai.model,
        pending: id(),
        answer: tr("Thinking…", "正在分析…"),
        evidence: ai.model,
      };
      const next = appendTurn(base, turn);
      log(tr("Question sent", "已发送问题"), turn.model, "AI Workspace", "user", {
        sessions: [next, ...others],
        activeSession: next.id,
      });
      void ai.reply(base, turn);
      if (view !== "ai") go("ai");
      return;
    }
    const next = appendTurn(
      base,
      base.scope.entry !== "notebook"
        ? offlineReply(question, tr)
        : respond(
            base,
            question,
            sessionFacts(base.scope, data),
            tr,
            approvedContext(data.notes, base.scope),
          ),
    );
    log(
      workspace ? tr("Agent offline", "Agent 离线") : tr("Local preview", "本地预览"),
      scopeName(base.scope, tr),
      "AI Workspace",
      "system",
      { sessions: [next, ...others], activeSession: next.id },
    );
    if (view !== "ai") go("ai");
  }

  function editSession(target: Session, patch?: { title: string } | { pinned: boolean }) {
    const label = !patch
      ? tr("Session deleted", "会话已删除")
      : "title" in patch
        ? tr("Session renamed", "会话已重命名")
        : patch.pinned
          ? tr("Session pinned", "会话已置顶")
          : tr("Session unpinned", "已取消置顶");
    log(label, scopeName(target.scope, tr), "AI Workspace", "user", {
      sessions: patch
        ? sessions.map((s) => (s.id === target.id ? { ...s, ...patch } : s))
        : sessions.filter((s) => s.id !== target.id),
      activeSession: !patch && target.id === session?.id ? undefined : session?.id,
    });
  }

  return { session, sessions, linkedTrials, ask, editSession };
}
