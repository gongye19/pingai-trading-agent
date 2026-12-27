import type { ReactNode } from "react";
import type { WorkItem } from "../../lib/api/operations";
import { useText, useTime } from "../shared/language";
import { workStates } from "../operations/operations";

export function MonitorState({ state }: { state: string }) {
  const tr = useText();
  return (
    <small className="track-state" data-state={state}>
      {state === "active"
        ? tr("Running", "运行中")
        : state === "inactive"
          ? tr("Inactive", "未运行")
          : workStates[state]
            ? tr(...workStates[state])
            : state}
    </small>
  );
}

export function CheckTime({ time }: { time?: string }) {
  const when = useTime();
  return time && Number.isFinite(Date.parse(time)) ? (
    <time dateTime={time} title={new Date(time).toLocaleString()}>
      {when(time)}
    </time>
  ) : (
    <>—</>
  );
}

export function Frequency({ seconds }: { seconds: number }) {
  const tr = useText();
  if (seconds % 3600 === 0)
    return <>{tr("Every " + seconds / 3600 + "h", "每 " + seconds / 3600 + " 小时")}</>;
  if (seconds % 60 === 0)
    return <>{tr("Every " + seconds / 60 + "m", "每 " + seconds / 60 + " 分钟")}</>;
  return <>{tr("Every " + seconds + "s", "每 " + seconds + " 秒")}</>;
}

export function Schedule({ spec }: { spec: WorkItem["spec"] }) {
  const tr = useText();
  return spec.dailyAt ? (
    <>
      {tr("Daily", "每天")} {spec.dailyAt} {spec.zone}
    </>
  ) : spec.interval && spec.interval > 0 ? (
    <Frequency seconds={spec.interval} />
  ) : (
    <>—</>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="monitor-field">
      <span>{label}</span>
      <span>{children}</span>
    </span>
  );
}

export function OrderTerms({ spec }: { spec: WorkItem["spec"] }) {
  const tr = useText();
  return (
    <>
      {spec.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${spec.usd}
      {spec.reduce && <small>{tr("Reduce only", "仅减仓")}</small>}
    </>
  );
}
