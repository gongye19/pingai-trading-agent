import { guidance, interrupt } from "../../lib/chat/chat-requests";
import { id, type Item } from "../../lib/local/demo";
import { offlineReply } from "../../lib/chat/commands";
import { approvedContext } from "../../lib/knowledge/notebook";
import { respond, scopeName } from "../../lib/local/chat";
import {
  editConversation,
  appendTurn,
  sessionFacts,
  type Scope,
  type Session,
  type Turn,
} from "../../lib/chat/sessions";
import { useText } from "../shared/language";
import type { Studio } from "../../lib/local/studio";
import type { useResearch } from "./use-research";

type Log = (
  title: string,
  detail: string,
  area: string,
  actor?: Item["actor"],
  values?: Partial<Studio> | ((prev: Studio) => Partial<Studio>),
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

  function ask(question: string, scope?: Scope, priorQuestions?: string[]) {
    if (!question) {
      choose();
      return false;
    }
    const base: Session = (!scope && session) || {
      id: id(),
      title: "",
      turns: [],
      scope: scope ?? { entry: "workspace" },
    };
    const workspace = base.scope.entry === "workspace";
    function append(turn: Turn, previous?: string) {
      return (prev: Studio) => {
        const all = prev.sessions ?? [];
        const current = all.find((s) => s.id === base.id);
        if (base === session && !current) return {};
        const thread = current ?? base;
        return {
          sessions: [
            appendTurn(previous ? interrupt(thread, previous) : thread, turn),
            ...all.filter((s) => s.id !== base.id),
          ],
          activeSession: base.id,
        };
      };
    }
    if (workspace && ai.model) {
      const pending = base.turns.find((t) => t.pending);
      const request = ai.begin(base.id, pending);
      if (!request) return false;
      const turn = {
        question,
        model: ai.model,
        pending: request.id,
        priorQuestions: pending ? guidance(pending) : priorQuestions,
        answer: tr("Thinking…", "正在分析…"),
        evidence: ai.model,
      };
      const display = request.previous
        ? { ...turn, stopping: true, answer: tr("Stopping previous reply…", "正在停止上一条回复…") }
        : turn;
      log(
        request.previous ? tr("Guidance added", "已补充说明") : tr("Question sent", "已发送问题"),
        turn.model,
        "AI Workspace",
        "user",
        append(display, request.previous),
      );
      void ai.reply(base, turn, request);
      if (view !== "ai") go("ai");
      return true;
    }
    const next = append(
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
      next,
    );
    if (view !== "ai") go("ai");
    return true;
  }

  function editSession(target: Session, patch?: { title: string } | { pinned: boolean }) {
    if (!patch && !ai.discard(target)) return;
    const label = !patch
      ? tr("Session deleted", "会话已删除")
      : "title" in patch
        ? tr("Session renamed", "会话已重命名")
        : patch.pinned
          ? tr("Session pinned", "会话已置顶")
          : tr("Session unpinned", "已取消置顶");
    const now = Date.now();
    log(label, scopeName(target.scope, tr), "AI Workspace", "user", (prev) =>
      editConversation(prev, target.id, patch, now),
    );
  }

  return { session, sessions, linkedTrials, ask, editSession };
}
