import { ForwardForm } from "./operations";
import { ExperimentPage, TrialReport } from "./experiments";
import { Progress } from "./run-tools";
import { ResearchPlan } from "./research-plan";
import { useText } from "./language";
import { trialTitle, type Studio, type Trial } from "../lib/studio";

// One experiment route: a running run, a server report, or the local wizard.
export function ExperimentView({
  trial,
  route,
  data,
  stop,
  start,
  openChat,
  record,
  publish,
  go,
}: {
  trial?: Trial;
  route: string;
  data: Studio;
  stop: (t: Trial) => void;
  start: (t: Trial) => void;
  openChat: (sessionId?: string) => void;
  record: (t: Trial) => void;
  publish: (t: Trial) => void;
  go: (path: string) => void;
}) {
  const tr = useText();
  const sourceChat = (t: Trial) =>
    !!t.sessionId && (data.sessions ?? []).some((s) => s.id === t.sessionId);
  if (!trial) return <p className="empty">{tr("Experiment unavailable", "找不到这个实验")}</p>;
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
  if (trial.remote)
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
  return (
    <ExperimentPage
      key={route}
      start={start}
      initial={trial}
      market={trial.stock ? "stocks" : "crypto"}
      data={data}
      go={go}
      record={record}
      publish={publish}
    />
  );
}
