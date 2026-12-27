import { reviewLink } from "../lib/operations";
import { flushSessions } from "../lib/persist";
import { restoreReport } from "../lib/report-facts";
import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import {
  ApiError,
  askModel,
  decideApproval,
  finishRemote,
  plannedTrial,
  pollRun,
  research,
  type Approval,
  type ChatReply,
  type Proposal,
  type RunReport,
} from "../lib/research";
import { changeRun, type Studio, type Trial } from "../lib/studio";
import { type Session, type Turn } from "../lib/sessions";
import { useText } from "./language";

export function useResearch(trials: Trial[], write: Dispatch<SetStateAction<Studio>>) {
  const tr = useText();
  const [model, setModel] = useState<string | null>();
  useEffect(() => {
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
  }, []);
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

  function confirm(proposal: Proposal, sessionId: string, question: string) {
    const t = plannedTrial(proposal, sessionId, question);
    write((prev) => (prev.trials.some((x) => x.id === t.id) ? prev : changeRun(prev, t)));
  }
  function toTurn(r: ChatReply, turn: Turn): Turn {
    const proposal = r.id && r.plan ? { id: r.id, plan: r.plan, model: r.model } : undefined;
    const tools = r.actions.flatMap((a) => ("id" in a ? (reviewLink(a) ?? []) : []));
    return {
      ...turn,
      pending: undefined,
      answer: r.answer,
      model: r.model,
      proposal,
      approval: r.approval ?? undefined,
      recall: r.recall,
      records: r.evidence,
      tools: tools.length ? tools : undefined,
      toolRead: r.actions.length > 0,
      suggestion: r.suggestion ? { ...r.suggestion, id: crypto.randomUUID() } : undefined,
      evidence: r.actions.length
        ? r.model + " · " + r.actions.map((a) => a.kind).join(", ")
        : [
            r.model,
            ...r.sources,
            ...(r.earlier ? [r.earlier + tr(" earlier excerpts", " 条早期对话")] : []),
          ].join(" · ") + tr(" · Research only.", " · 仅供研究。"),
    };
  }
  function failed(e: unknown, turn: Turn): Turn {
    const status = e instanceof ApiError ? e.status : 0;
    const answer =
      status === 429
        ? tr("GLM is busy or out of quota. Try again later.", "GLM 繁忙或额度不足，请稍后重试。")
        : status === 401
          ? tr("Session expired. Reload to sign in again.", "登录已过期，请刷新后重新登录。")
          : status === 409
            ? tr(
                "This request was already decided or has expired. Nothing new was sent.",
                "该请求已处理或已过期，未重复提交。",
              )
            : tr("No verified GLM response. Please try again.", "未获得通过校验的 GLM 回复，请重试。");
    return { ...turn, pending: undefined, error: true, answer };
  }
  function place(sessionId: string, pending: string | undefined, result: Turn) {
    write((prev) => {
      // A clarified strategy starts its backtest on the server; track it here too.
      const t = result.proposal
        ? plannedTrial(result.proposal, sessionId, result.question)
        : undefined;
      const next = t && !prev.trials.some((x) => x.id === t.id) ? changeRun(prev, t) : prev;
      return {
        ...next,
        sessions: next.sessions?.map((s) =>
          s.id === sessionId
            ? { ...s, turns: s.turns.map((x) => (x.pending === pending ? result : x)) }
            : s,
        ),
      };
    });
  }
  async function reply(base: Session, turn: Turn) {
    let result: Turn;
    try {
      // The server reads history from the synced session, so send pending edits first.
      await flushSessions();
      result = toTurn(await askModel(base, turn.question), turn);
    } catch (e) {
      result = failed(e, turn);
    }
    place(base.id, turn.pending, result);
  }
  // The person's decision on a paused run: mark it, then show how the run continued.
  async function decide(sessionId: string, index: number, approval: Approval, approve: boolean) {
    const pending = crypto.randomUUID();
    const shell: Turn = {
      question: approve
        ? tr("Approved in review", "已在弹窗中批准")
        : tr("Declined in review", "已在弹窗中拒绝"),
      answer: tr("Continuing…", "正在继续…"),
      evidence: "",
      pending,
    };
    const decided = approve ? ("approved" as const) : ("declined" as const);
    shell.decision = decided;
    write((prev) => ({
      ...prev,
      sessions: prev.sessions?.map((s) =>
        s.id === sessionId
          ? {
              ...s,
              turns: [
                ...s.turns.map((t, i) =>
                  i === index && t.approval ? { ...t, approval: { ...t.approval, decided } } : t,
                ),
                { ...shell, model: s.turns[index]?.model },
              ],
            }
          : s,
      ),
    }));
    let result: Turn;
    try {
      result = toTurn(await decideApproval(approval.run, approve), shell);
    } catch (e) {
      result = failed(e, shell);
      // The server claims a run once, so offering the dialog again cannot double-send.
      if (!(e instanceof ApiError && e.status === 409))
        write((prev) => ({
          ...prev,
          sessions: prev.sessions?.map((s) =>
            s.id === sessionId
              ? {
                  ...s,
                  turns: s.turns.map((t, i) =>
                    i === index && t.approval ? { ...t, approval: { ...t.approval, decided: undefined } } : t,
                  ),
                }
              : s,
          ),
        }));
    }
    place(sessionId, pending, result);
  }
  return { model, reply, confirm, decide };
}
