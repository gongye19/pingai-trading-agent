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
