import type { Trial } from "../../lib/local/studio";
import { dataName } from "../../lib/api/research";
import { useText } from "../shared/language";
export function Progress({ trial: t }: { trial: Trial }) {
  const tr = useText();
  if (!t.remote) return null;
  return (
    <span className="run-progress" role="status">
      <small>
        {tr("Calculating backtest", "正在回放历史行情")}
        {t.remote.plan.source && " · " + dataName(t.remote.plan)}
      </small>
      <progress />
    </span>
  );
}
