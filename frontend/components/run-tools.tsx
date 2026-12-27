import { ArrowRight, FlaskConical } from "lucide-react";
import { money } from "../lib/demo";
import { trialTitle, periodName, type Trial } from "../lib/studio";
import { dataName } from "../lib/research";
import { useText } from "./language";
export function Progress({ trial: t }: { trial: Trial }) {
  const tr = useText();
  if (!t.remote) return null;
  return (
    <span className="run-progress" role="status">
      <small>
        {dataName(t.remote.plan)} · {tr("Calculating backtest", "正在回放历史行情")}
      </small>
      <progress />
    </span>
  );
}
export function RunCard({
  trial: t,
  go,
  stop,
}: {
  trial: Trial;
  go: (path: string) => void;
  stop: () => void;
}) {
  const tr = useText();
  return (
    <section className="run-card card" aria-live="polite" data-run={t.id}>
      <div className="line">
        <strong>
          <FlaskConical size={16} /> {trialTitle(t)}
        </strong>
        <small>{t.state === "Running" ? tr("Calculating", "计算中") : tr(t.state)}</small>
      </div>
      {t.state === "Running" ? (
        <Progress trial={t} />
      ) : (
        t.result && (
          <p>
            {t.remote && dataName(t.remote.plan) + " · " + t.remote.plan.mode.toUpperCase()} ·{" "}
            {tr(periodName(t.window))} · {tr("Net P&L")}{" "}
            <b className={t.result.net < 0 ? "neg" : "pos"}>{money(t.result.net, true)}</b> ·{" "}
            {tr("Max drawdown")} {t.result.drawdown.toFixed(2)}%
          </p>
        )
      )}
      {t.remote && t.outcome && <p>{tr(t.outcome)}</p>}
      <div className="actions start">
        <button className="subtle" onClick={() => go("experiment/" + t.id)}>
          {tr("View experiment", "查看实验")}
          <ArrowRight size={14} />
        </button>
        {t.state === "Running" && (
          <button className="subtle" onClick={stop}>
            {tr("Cancel run")}
          </button>
        )}
      </div>
    </section>
  );
}
