import { id, interpret, type Item, type Market } from "../lib/demo";
import { localIntent, memoryIntent } from "../lib/ask-intent";
import { workspacePage } from "../lib/commands";
import { approvedContext } from "../lib/notebook";
import { latestFigures } from "../lib/report-facts";
import { respond, scopeName } from "../lib/chat";
import { appendTurn, sessionFacts, type Scope, type Session } from "../lib/sessions";
import { canPublish, refine, type Job, type Studio, type Trial } from "../lib/studio";
import { propose } from "./experiments";
import { useText } from "./language";
import { jobFrom } from "./research";
import type { useResearch } from "./use-research";

type Log = (
  title: string,
  detail: string,
  area: string,
  actor?: Item["actor"],
  values?: Partial<Studio>,
) => void;

// Routes each chat message: memory review, a workspace page, a local shortcut, the
// model (with server tools), or the offline demo answer. Owns no state of its own.
export function useChat({
  data,
  write,
  log,
  enabled,
  ai,
  view,
  market,
  go,
  choose,
  openMemory,
  startJob,
  clarify,
  publish,
}: {
  data: Studio;
  write: (update: (prev: Studio) => Studio) => void;
  log: Log;
  enabled: boolean;
  ai: ReturnType<typeof useResearch>;
  view: string;
  market: Market;
  go: (to: string) => void;
  choose: (sessionId?: string) => void;
  openMemory: () => void;
  startJob: (j: Job) => void;
  clarify: (t: Trial) => void;
  publish: (p: { trial: Trial; text?: string }) => void;
}) {
  const tr = useText();
  const sessions = data.sessions ?? [];
  const session = sessions.find((s) => s.id === data.activeSession);
  const linkedTrials = session ? data.trials.filter((t) => t.sessionId === session.id) : [];

  // A follow-up such as "make it 5 days" refines the most recent priced idea in the chat.
  function draftFromChat(q: string, turns: Session["turns"]) {
    const draft = propose(q, market);
    if (draft.rule || !turns.length || !refine(draft, q) || /不要|停止|取消|暂停|cancel|stop/i.test(q))
      return draft;
    for (let i = turns.length - 1; i >= 0; i--) {
      let prior = propose(turns[i].question, market);
      if (prior.rule) {
        if (interpret(q).asset && interpret(q).asset !== prior.rule.symbol) return draft;
        for (const turn of turns.slice(i + 1)) prior = refine(prior, turn.question) ?? prior;
        return refine(prior, q) ?? draft;
      }
      if (!refine(prior, turns[i].question)) break;
    }
    return draft;
  }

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
    const memory = enabled && workspace ? memoryIntent(question) : undefined;
    if (memory?.kind === "manage") {
      openMemory();
      return;
    }
    if (memory?.kind === "remember") {
      const next = appendTurn(base, {
        question,
        answer: tr(
          "Review this memory before saving it for future chats.",
          "请确认这条记忆，保存后可用于后续对话。",
        ),
        evidence: tr("Pending confirmation", "待你确认"),
        suggestion: { id: crypto.randomUUID(), kind: "preference", body: memory.body },
      });
      write((prev) => ({
        ...prev,
        sessions: [next, ...(prev.sessions ?? []).filter((s) => s.id !== base.id)],
        activeSession: base.id,
      }));
      return;
    }
    const destination = workspace ? workspacePage(question) : undefined;
    const { tracking, wantsPaper, requestRun } = workspace
      ? localIntent(question, enabled && !!ai.model)
      : { tracking: false, wantsPaper: false, requestRun: false };
    if (tracking) startJob({ ...jobFrom(question), sessionId: base.id });
    const others = sessions.filter((s) => s.id !== base.id);
    if (workspace && !destination && !tracking && !wantsPaper && ai.model) {
      if (base.turns.some((t) => t.pending)) return;
      // Saved ledger figures answer "what was the drawdown" without model arithmetic.
      const figures = latestFigures(question, linkedTrials);
      if (figures) {
        const next = appendTurn(base, figures);
        log(tr("Backtest results", "回测结果"), figures.evidence, "AI Workspace", "system", {
          sessions: [next, ...others],
          activeSession: next.id,
        });
        return;
      }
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
      void ai.reply(base, turn, linkedTrials);
      if (view !== "ai") go("ai");
      return;
    }
    const requested = requestRun ? draftFromChat(question, base.turns) : undefined;
    if (requested?.rule) clarify({ ...requested, sessionId: base.id });
    const candidates = linkedTrials.filter((t) => canPublish(t, data.strategies));
    if (wantsPaper && candidates.length === 1) publish({ trial: candidates[0], text: question });
    const next = appendTurn(
      base,
      destination
        ? {
            question,
            answer: tr(
              "Open the linked page to review its current records.",
              "可以打开下方页面查看当前记录。",
            ),
            evidence: tr("Workspace", "工作区"),
          }
        : tracking
          ? {
              question,
              answer: tr(
                "I prepared a signal. Review its schedule and delivery preferences before saving.",
                "已整理成信号草稿，请核对执行频率和提醒条件后保存。",
              ),
              evidence: tr("Signals"),
            }
          : wantsPaper
            ? {
                question,
                answer:
                  linkedTrials.some((t) => t.remote) && !candidates.length
                    ? tr(
                        "Historical experiments are research only. Testnet is not connected.",
                        "历史回测仅用于研究，当前未连接测试网。",
                      )
                    : candidates.length === 1
                      ? tr(
                          "Review the paper settings before publishing.",
                          "已预填模拟盘参数，请核对后发布。",
                        )
                      : tr(
                          "Choose a completed experiment with fills to publish.",
                          "请从有成交的已完成实验中选择要发布的版本。",
                        ),
                evidence: tr("Experiments"),
              }
            : respond(
                base,
                question,
                sessionFacts(base.scope, data),
                tr,
                approvedContext(data.notes, base.scope),
              ),
    );
    log(
      base.turns.length ? tr("Follow-up answered", "已回复追问") : tr("Session started", "已创建会话"),
      scopeName(base.scope, tr),
      "AI Workspace",
      "ai",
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

  // A saved memory suggestion resolves in place; local answers also say where it went.
  function resolveMemory(index: number, saved: boolean) {
    write((prev) => ({
      ...prev,
      sessions: prev.sessions?.map((s) =>
        s.id !== session?.id
          ? s
          : {
              ...s,
              turns: s.turns.map((t, i) =>
                i !== index
                  ? t
                  : {
                      ...t,
                      suggestion: undefined,
                      evidence: saved ? tr("Memory saved", "记忆已保存") : tr("Not saved", "未保存"),
                      answer: t.model
                        ? t.answer
                        : saved
                          ? tr(
                              "Memory saved. Manage it in Settings → Memory.",
                              "记忆已保存，可在设置 → 记忆中管理。",
                            )
                          : tr("Memory dismissed.", "未保存这条记忆。"),
                    },
              ),
            },
      ),
    }));
  }

  return { session, sessions, linkedTrials, ask, editSession, draftFromChat, resolveMemory };
}
