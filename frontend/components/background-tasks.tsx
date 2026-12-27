import { useState } from "react";
import { IdeaDetail } from "./ideas";
import { ArrowUpRight, LoaderCircle } from "lucide-react";
import { backgroundTasks, ideaReceipt, type Turn } from "../lib/sessions";
import type { Trial } from "../lib/studio";
import { Mark } from "./art";
import { useText } from "./language";
import { useOps } from "./operations";

export function TaskStatus({
  sessionId,
  trials,
  stop,
}: {
  sessionId: string;
  trials: Trial[];
  stop: (trial: Trial) => void;
}) {
  const tr = useText();
  const { items, offline } = useOps();
  const tasks = backgroundTasks(sessionId, items, trials);
  if (!tasks.length) return null;
  return (
    <div className="background-tasks" role="status">
      {tasks.map((task) => (
        <div key={task.kind + task.id}>
          <LoaderCircle size={14} aria-hidden="true" />
          <span title={task.title}>
            {task.kind === "idea" ? tr("Checking idea", "验证想法") : tr("Backtesting", "正在回测")}{" "}
            · {task.title}
          </span>
          {task.kind === "trial" && (
            <button className="subtle" type="button" onClick={() => stop(task.trial)}>
              {tr("Cancel run", "取消回测")}
            </button>
          )}
        </div>
      ))}
      <small>
        {offline
          ? tr("Waiting to reconnect", "等待重新连接")
          : tr("I’ll reply here when finished.", "完成后我会在这里回复。")}
      </small>
    </div>
  );
}

export function TaskReceipt({
  turn,
  sessionId,
  trials,
  go,
}: {
  turn: Turn;
  sessionId: string;
  trials: Trial[];
  go: (path: string) => void;
}) {
  const { items } = useOps();
  const tr = useText();
  const [opened, show] = useState(false);
  const idea = items.find(
    (i) => i.id === turn.ideaResult && i.kind === "idea" && i.session_id === sessionId,
  );
  const trial =
    turn.trialResult &&
    trials.find(
      (t) =>
        t.id === turn.trialResult &&
        t.sessionId === sessionId &&
        (t.state !== "Completed" || t.result) &&
        t.outcome !== "Experiment expired. Request a new plan.",
    );
  return (
    <article className="task-receipt">
      {opened && idea && <IdeaDetail item={idea} close={() => show(false)} />}
      <div className="reply">
        <Mark size={25} />
        <div>
          <p>{turn.ideaResult ? ideaReceipt(turn, idea, tr) : turn.answer}</p>
          {(idea || trial) && (
            <button
              className="subtle"
              onClick={() => (idea ? show(true) : trial && go("experiment/" + trial.id))}
            >
              {tr("Details", "详情")}
              {idea && " · " + (turn.resultTitle || idea.spec.title || tr("Idea", "想法"))}{" "}
              <ArrowUpRight size={14} />
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
