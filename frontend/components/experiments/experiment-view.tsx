import { eligibleExperiment } from "../../lib/strategies/strategy-board";
import { TrialReport } from "./experiments";
import { Progress } from "../chat/run-tools";
import { useText } from "../shared/language";
import { trialTitle, type Studio, type Trial } from "../../lib/local/studio";

export function ExperimentView({
  trial,
  data,
  stop,
  openChat,
  board,
}: {
  trial?: Trial;
  data: Studio;
  stop: (t: Trial) => void;
  board: () => void;
  openChat: (sessionId?: string) => void;
}) {
  const tr = useText();
  const sourceChat = (t: Trial) =>
    !!t.sessionId && (data.sessions ?? []).some((s) => s.id === t.sessionId);
  if (!trial?.remote)
    return <p className="empty">{tr("Experiment unavailable", "找不到这个实验")}</p>;
  if (trial.state === "Running")
    return (
      <section className="card padded stack">
        <h2>{trialTitle(trial)}</h2>
        <Progress trial={trial} />
        <div className="actions start">
          <button className="secondary" onClick={() => stop(trial)}>
            {tr("Cancel run")}
          </button>
          {sourceChat(trial) && (
            <button className="primary" onClick={() => openChat(trial.sessionId)}>
              {tr("Source chat", "来源对话")}
            </button>
          )}
        </div>
      </section>
    );
  return (
    <section className="stack saved-experiment">
      <div className="line">
        <div>
          <h2>{trial.remote.plan.name}</h2>
          <small>
            {trial.remote.plan.symbol} · {tr(trial.state)} · {trial.window} {tr("days", "天")}
          </small>
        </div>
        <div className="actions">
          {eligibleExperiment(trial) && (
            <button className="secondary" onClick={board}>
              {tr("Strategy board", "策略看板")}
            </button>
          )}
          {sourceChat(trial) && (
            <button className="secondary" onClick={() => openChat(trial.sessionId)}>
              {tr("Source chat", "来源对话")}
            </button>
          )}
        </div>
      </div>
      {!trial.result && trial.outcome && <p>{tr(trial.outcome)}</p>}
      {trial.result && (
        <div className="card padded">
          <TrialReport key={trial.id} t={trial} />
        </div>
      )}
    </section>
  );
}
