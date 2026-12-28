import { useState } from "react";
import { IdeaDetail } from "../experiments/ideas";
import { LoaderCircle } from "lucide-react";
import { type BackgroundTask, ideaReceipt, type Turn } from "../../lib/chat/sessions";
import type { Trial } from "../../lib/local/studio";
import { usd } from "../../lib/api/market";
import { Mark } from "../shared/art";
import { useText } from "../shared/language";
import { RecordCard } from "./record-card";
import { receiptState } from "../../lib/accounts/execution";
import { useOps, verdicts } from "../operations/operations";

export function TaskStatus({
  tasks,
  open,
  stop,
}: {
  tasks: BackgroundTask[];
  open: (task: BackgroundTask) => void;
  stop: (trial: Trial) => void;
}) {
  const tr = useText();
  const { offline } = useOps();
  if (!tasks.length) return null;
  return (
    <div className="background-tasks" role="status">
      {tasks.map((task) => (
        <div key={task.kind + task.id}>
          <button className="task-open" type="button" title={task.title} onClick={() => open(task)}>
            <LoaderCircle size={14} aria-hidden="true" />
            <span>
              {task.kind === "idea" ? tr("Checking idea", "验证想法") : tr("Backtesting", "正在回测")}
              {task.title && " · " + task.title}
            </span>
          </button>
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
          {idea ? (
            <RecordCard
              kind="idea"
              title={idea.spec.hypothesis || idea.spec.title || tr("Idea", "想法")}
              state={idea.result.verdict || idea.state}
              status={
                idea.result.verdict
                  ? tr(...verdicts[idea.result.verdict])
                  : receiptState(idea.state, tr)
              }
              open={() => show(true)}
            >
              {ideaReceipt(turn, idea, tr)}
            </RecordCard>
          ) : trial ? (
            <RecordCard
              kind="backtest"
              title={trial.remote?.plan.name || trial.idea}
              status={tr(trial.state)}
              state={trial.state.toLowerCase()}
              open={() => go("experiment/" + trial.id)}
            >
              {trial.state === "Completed" && trial.result ? (
                <>
                  {trial.window} {tr("days", "天")} · {tr("Net P&L", "净盈亏")}{" "}
                  <b className={trial.result.net < 0 ? "neg" : "pos"}>
                    {Number.isFinite(trial.result.net) ? usd(trial.result.net, true) : "—"}
                  </b>
                  {" · "}
                  {tr("Max drawdown", "最大回撤")}{" "}
                  {Number.isFinite(trial.result.drawdown)
                    ? trial.result.drawdown.toFixed(2) + "%"
                    : "—"}
                </>
              ) : (
                trial.outcome && tr(trial.outcome)
              )}
            </RecordCard>
          ) : (
            <p>{turn.ideaResult ? ideaReceipt(turn, idea, tr) : turn.answer}</p>
          )}
        </div>
      </div>
    </article>
  );
}
