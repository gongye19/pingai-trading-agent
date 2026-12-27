import { ForwardForm } from "./operations";
import { TrialReport } from "./experiments";
import { Progress } from "./run-tools";
import { ResearchPlan } from "./research-plan";
import { useText } from "./language";
import { trialTitle, type Studio, type Trial } from "../lib/studio";

export function ExperimentView({
  trial,
  data,
  stop,
  openChat,
}: {
  trial?: Trial;
  data: Studio;
  stop: (t: Trial) => void;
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
    <section className="stack">
      <div className="line">
        <h2>{tr(trial.state)}</h2>
        {sourceChat(trial) && (
          <button className="secondary" onClick={() => openChat(trial.sessionId)}>
            {tr("Source chat", "来源对话")}
          </button>
        )}
      </div>
      <ResearchPlan proposal={trial.remote} />
      <ForwardForm key={trial.id} trial={trial} />
      {trial.outcome && <p>{tr(trial.outcome)}</p>}
      {trial.result && (
        <div className="card padded">
          <TrialReport key={trial.id} t={trial} />
          <small title={trial.snapshot}>
            {tr("Data snapshot", "数据快照")} · {trial.snapshot?.slice(0, 12)}
          </small>
        </div>
      )}
    </section>
  );
}
