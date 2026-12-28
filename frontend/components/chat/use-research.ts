import { marketSources } from "../../lib/api/sources";
import { ChatRequests } from "../../lib/chat/chat-requests";
import { publicationRefusal } from "../../lib/strategies/strategy-board";
import { reviewLink } from "../../lib/api/operations";
import { flushSessions } from "../../lib/workspace/persist";
import { restoreReport } from "../../lib/chat/report-facts";
import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import {
  ApiError,
  askModel,
  stopChat,
  decideApproval,
  finishRemote,
  plannedTrial,
  pollRun,
  research,
  type Approval,
  type ChatReply,
  type RunReport,
} from "../../lib/api/research";
import { changeRun, type Studio, type Trial } from "../../lib/local/studio";
import {
  approvalState,
  createPreview,
  failedChatTurn,
  finishTurn,
  preview,
  type Session,
  type Turn,
} from "../../lib/chat/sessions";
import { useText } from "../shared/language";
import { useOps } from "../operations/operations";

export function useResearch(
  trials: Trial[],
  write: Dispatch<SetStateAction<Studio>>,
  active: boolean,
) {
  const tr = useText(),
    { trades, items, refresh } = useOps();
  const [requests] = useState(() => new ChatRequests());
  useEffect(() => () => requests.dispose(), [requests]);
  const submitted = useRef(new Set<string>());
  const [model, setModel] = useState<string | null>();
  useEffect(() => {
    if (!active || model !== undefined) return;
    // A brief API hiccup must not silently switch the workspace to the local demo.
    let stopped = false,
      timer: ReturnType<typeof setTimeout> | undefined;
    function load(attempt: number) {
      research<{ model: string | null }>("model")
        .then((info) => !stopped && setModel(info.model))
        .catch(() => {
          if (stopped) return;
          if (attempt < 3) timer = setTimeout(() => load(attempt + 1), 2000 * (attempt + 1));
          else setModel(null);
        });
    }
    load(0);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [active, model]);
  const keys = trials
    .filter((t) => t.remote && t.state === "Running")
    .map((t) => t.id)
    .join(",");
  const reports = trials
    .filter((t) => t.remote && t.state === "Completed" && !t.result)
    .map((t) => t.id)
    .join(",");
  useEffect(() => {
    if (!reports) return;
    let cancelled = false;
    void (async () => {
      for (const id of reports.split(",")) {
        try {
          const report = await research<RunReport>("runs/" + id);
          if (cancelled) return;
          write((prev) => restoreReport(prev, id, report));
        } catch {
          if (cancelled) return;
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reports, write]);
  useEffect(() => {
    if (!keys) return;
    let cancelled = false;
    const timers = new Set<ReturnType<typeof setTimeout>>();
    async function poll(id: string, failures = 0) {
      let delay = 850;
      try {
        const report = await pollRun(id);
        if (cancelled) return;
        if (report.status !== "Draft" && report.status !== "Running") {
          write((prev) => finishRemote(prev, id, report));
          return;
        }
        failures = 0;
      } catch (e) {
        if (cancelled) return;
        const expired = e instanceof ApiError && e.status === 404;
        if (expired) {
          write((prev) =>
            finishRemote(prev, id, {
              status: "Failed",
              message: "Experiment expired. Request a new plan.",
            }),
          );
          return;
        }
        delay = Math.min(30000, 1500 * ++failures);
      }
      const timer = setTimeout(() => {
        timers.delete(timer);
        void poll(id, failures);
      }, delay);
      timers.add(timer);
    }
    keys.split(",").forEach((id) => void poll(id));
    return () => {
      cancelled = true;
      timers.forEach(clearTimeout);
    };
  }, [keys, write]);

  function toTurn(r: ChatReply, turn: Turn): Turn {
    const proposal = r.id && r.plan ? { id: r.id, plan: r.plan, model: r.model } : undefined;
    const tools = r.actions.flatMap((a) => ("id" in a ? (reviewLink(a) ?? []) : []));
    return {
      ...turn,
      pending: undefined,
      answer: r.answer,
      sources: marketSources(r.sources),
      access: r.access,
      model: r.model,
      proposal,
      alertForm: !r.approval && !tools.length ? r.alertForm ?? undefined : undefined,
      approval: r.approval ?? undefined,
      recall: r.recall,
      records: r.evidence,
      tools: tools.length ? tools : undefined,
      toolRead: r.actions.length > 0,
      memorySaved: r.memorySaved ?? undefined,
      evidence: r.memorySaved
        ? r.model + tr(" · Memory saved", " · 记忆已保存")
        : r.actions.length
          ? r.model + " · " + r.actions.map((a) => a.kind).join(", ")
          : [
              r.model,
              ...r.sources,
              ...(r.earlier ? [r.earlier + tr(" earlier excerpts", " 条早期对话")] : []),
            ].join(" · ") + tr(" · Research only.", " · 仅供研究。"),
    };
  }
  function place(sessionId: string, pending: string, result: Turn, run?: string) {
    write((prev) => {
      if (
        !prev.sessions?.some(
          (s) => s.id === sessionId && s.turns.some((t) => t.pending === pending),
        )
      )
        return prev;
      // A clarified strategy starts its backtest on the server; track it here too.
      const t = result.proposal
        ? plannedTrial(result.proposal, sessionId, result.question)
        : undefined;
      const next = t && !prev.trials.some((x) => x.id === t.id) ? changeRun(prev, t) : prev;
      return {
        ...next,
        sessions: next.sessions?.map((s) =>
          s.id === sessionId ? { ...s, turns: finishTurn(s.turns, pending, result, run) } : s,
        ),
      };
    });
  }
  function chatFailure(turn: Turn, error: unknown, partial = false) {
    const status = error instanceof ApiError ? error.status : 0;
    const detail = error instanceof ApiError ? error.detail : "";
    const failure = failedChatTurn(turn, status, partial, detail);
    const refusal =
      error instanceof ApiError ? publicationRefusal(status, error.detail, tr) : undefined;
    return refusal
      ? { ...failure, retryable: false, answer: tr("Request refused. ", "请求已拒绝。") + refusal }
      : failure;
  }
  function discard(session: Session) {
    if (session.turns.some((t) => t.pending && t.decision)) return false;
    return requests.discard(session.id, (id) => void stopChat(session.id, id).catch(() => {}));
  }
  async function stop(sessionId: string, turn: Turn) {
    const id = turn.pending;
    if (!id || !requests.stop(sessionId, id)) return;
    const stopped = { question: turn.question, evidence: "", interrupted: true };
    place(sessionId, id, {
      ...stopped,
      pending: id,
      stopping: true,
      answer: tr("Stopping…", "正在停止…"),
    });
    let answer: string;
    try {
      await stopChat(sessionId, id);
      answer = tr(
        "Reply stopped. Actions already started may still complete.",
        "已停止回复。已发起的操作仍可能完成。",
      );
    } catch {
      answer = tr(
        "Stop not confirmed. Check notifications and related records.",
        "未能确认停止，请核对通知和相关记录。",
      );
    }
    requests.finish(sessionId, id);
    place(sessionId, id, { ...stopped, error: true, answer });
    void refresh();
  }
  async function reply(
    base: Session,
    turn: Turn,
    request: NonNullable<ReturnType<ChatRequests["begin"]>>,
  ) {
    const {
      id,
      controller: { signal },
      previous,
    } = request;
    if (previous) {
      try {
        await stopChat(base.id, previous);
      } catch {
        if (signal.aborted) return;
        requests.finish(base.id, id);
        place(base.id, id, {
          ...turn,
          pending: undefined,
          error: true,
          answer: tr(
            "Stop not confirmed. Your follow-up wasn't sent. Check notifications and related records.",
            "未能确认停止，补充问题未发送。请核对通知和相关记录。",
          ),
        });
        void refresh();
        return;
      }
      if (signal.aborted) return;
      request.phase = "reply";
    }
    const live = createPreview("syncing");
    place(base.id, id, { ...turn, [preview]: live });
    let result: Turn;
    try {
      await flushSessions();
      signal.throwIfAborted();
      live.requestPhase("waiting");
      result = toTurn(
        await askModel(base, turn.question, live.append, live.progress, {
          requestId: id,
          signal,
          priorQuestions: turn.priorQuestions,
        }),
        turn,
      );
    } catch (e) {
      if (signal.aborted) return;
      result = chatFailure(turn, e, !!live.read() || live.steps().length > 0);
    }
    if (signal.aborted) return;
    // A follow-up may supersede an order, alert or strategy before the next poll.
    const reviewing = base.turns.some(({ approval, tool, tools = tool ? [tool] : [] }) => {
      if (!approval) return false;
      const revision = tools.find((link) => link.id === approval.id)?.revision;
      return approvalState(approval, [...trades, ...items], revision) === "ready";
    });
    // Only a prior approval needs reconciliation before unlocking the thread.
    if (reviewing) {
      live.requestPhase("refreshing");
      await refresh();
    }
    if (signal.aborted) return;
    requests.finish(base.id, id);
    place(base.id, id, { ...result, steps: live.steps(), durationMs: live.elapsed() });
    if (!reviewing && (result.approval || result.tools?.length)) void refresh();
  }
  async function decide(sessionId: string, index: number, approval: Approval, approve: boolean) {
    // Lock synchronously before the pending state renders. A lost response may still
    // mean the server has claimed the run, so never send a second decision for it.
    if (submitted.current.has(approval.run)) return;
    const request = requests.begin(sessionId, undefined, true);
    if (!request) return;
    submitted.current.add(approval.run);
    const pending = request.id,
      live = createPreview("approval");
    const shell: Turn = {
      question: tr("Request review", "请求复核"),
      answer: tr("Continuing…", "正在继续…"),
      evidence: "",
      pending,
      decision: "unconfirmed",
    };
    write((prev) => ({
      ...prev,
      sessions: prev.sessions?.map((s) =>
        s.id === sessionId
          ? {
              ...s,
              turns: [
                ...s.turns.map((t) =>
                  t.approval?.run === approval.run
                    ? { ...t, approval: { ...t.approval, closed: true } }
                    : t,
                ),
                { ...shell, model: s.turns[index]?.model, [preview]: live },
              ],
            }
          : s,
      ),
    }));
    let result: Turn;
    try {
      const reply = await decideApproval(approval.run, approve, live.append, live.progress);
      result = toTurn(reply, {
        ...shell,
        decision: approve ? "approved" : "declined",
        question: approve ? tr("Approved", "已批准") : tr("Declined", "已拒绝"),
      });
    } catch (e) {
      result = chatFailure(shell, e);
      if (e instanceof ApiError && e.status === 409) result.decision = "conflict";
    }
    requests.finish(sessionId, pending);
    place(
      sessionId,
      pending,
      { ...result, steps: live.steps(), durationMs: live.elapsed() },
      approval.run,
    );
    void refresh();
  }
  return { model, begin: requests.begin.bind(requests), reply, stop, discard, decide };
}
