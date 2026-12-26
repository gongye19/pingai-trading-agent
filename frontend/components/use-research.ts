import { reviewLink } from "../lib/operations";
import { flushSessions } from "../lib/persist";
import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { askModel, finishRemote, plannedTrial, pollRun, research, type Proposal } from "../lib/research";
import { changeRun, type Studio, type Trial } from "../lib/studio";
import { type Session, type Turn } from "../lib/sessions";
import { useText } from "./language";

export function useResearch(running: Trial[], write: Dispatch<SetStateAction<Studio>>) {
  const tr = useText();
  const [model, setModel] = useState<string | null>();
  useEffect(() => {
    research<{ model: string | null }>("model")
      .then((info) => setModel(info.model))
      .catch(() => setModel(null));
  }, []);
  const keys = running
    .filter((t) => t.remote)
    .map((t) => t.id)
    .join(",");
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
        const expired = e instanceof Error && e.message === "404";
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
    write((prev) => (prev.trials.some((x) => x.id === t.id) ? prev : changeRun(prev, t, t.date)));
  }
  async function reply(base: Session, turn: Turn, trials: Trial[]) {
    let result: Turn;
    try {
      await flushSessions();
      const r = await askModel(base, turn.question, trials);
      const proposal = r.id && r.plan ? { id: r.id, plan: r.plan, model: r.model } : undefined;
      result = {
        ...turn,
        pending: undefined,
        answer: r.answer,
        model: r.model,
        proposal,
        recall: r.recall,
        tool: reviewLink(r.action),
        toolRead: !!r.action,
        suggestion: r.suggestion ? { ...r.suggestion, id: crypto.randomUUID() } : undefined,
        evidence: r.action
          ? r.model + " · " + r.action.kind
          : r.model +
            (r.earlier ? " · " + r.earlier + tr(" earlier excerpts", " 条早期对话") : "") +
            tr(" · Research only.", " · 仅供研究。"),
      };
    } catch (e) {
      const status = e instanceof Error ? e.message : "";
      const answer =
        status === "429"
          ? tr("GLM is busy or out of quota. Try again later.", "GLM 繁忙或额度不足，请稍后重试。")
          : status === "422"
            ? tr("Message too long. Please shorten it.", "消息过长，请缩短后重试。")
            : tr("No verified GLM response. Please try again.", "未获得通过校验的 GLM 回复，请重试。");
      result = { ...turn, pending: undefined, error: true, answer };
    }
    write((prev) => ({
      ...prev,
      sessions: prev.sessions?.map((s) =>
        s.id === base.id
          ? { ...s, turns: s.turns.map((t) => (t.pending === turn.pending ? result : t)) }
          : s,
      ),
    }));
  }
  return { model, reply, confirm };
}
