import { CirclePause, CirclePlay } from "lucide-react";
import { useState } from "react";
import { command, type WorkItem } from "../../lib/api/operations";
import { signalMove, type monitorGroups } from "../../lib/signals/monitors";
import { useAction, useOps } from "../operations/operations";
import { useText } from "../shared/language";
import { ServerSignal } from "./signal-card";
import "./signal-board.css";

export function SignalBoard({
  groups,
  open,
}: {
  groups: ReturnType<typeof monitorGroups>;
  open: (item: WorkItem) => void;
}) {
  const tr = useText();
  const { offline } = useOps();
  const { act, busy, error } = useAction();
  const [drag, setDrag] = useState<WorkItem>();
  const [stale, setStale] = useState(false);
  const locked = offline || busy;
  return (
    <>
      {(error || stale) && (
        <small role="alert">
          {stale
            ? tr("Signal changed. Review it before moving.", "信号已变更，请核对后再移动。")
            : error}
        </small>
      )}
      <div className="signal-board" aria-busy={busy}>
        {(["active", "paused"] as const).map((lane) => {
          const Icon = lane === "active" ? CirclePlay : CirclePause;
          const target = !!drag && !locked && drag.state !== lane;
          const label = lane === "active" ? tr("Running", "运行中") : tr("Paused", "已暂停");
          return (
            <section
              key={lane}
              data-lane={lane}
              data-target={target}
              aria-label={label}
              onDragOver={(event) => {
                if (!target) return;
                event.preventDefault();
                event.dataTransfer.dropEffect = "move";
              }}
              onDrop={(event) => {
                if (!target || !drag) return;
                event.preventDefault();
                setDrag(undefined);
                const current = groups.all.find((i) => i.id === drag.id);
                const action = signalMove(drag, current, lane);
                if (!action) return setStale(true);
                void act(() => command(drag, action));
              }}
            >
              <h2>
                <Icon size={16} aria-hidden />
                {label}
                <span>{groups[lane].length}</span>
              </h2>
              <div className="watch-grid">
                {groups[lane].map((item) => (
                  <ServerSignal
                    key={item.id}
                    item={item}
                    open={() => open(item)}
                    drag={
                      locked
                        ? undefined
                        : {
                            onDragStart(event) {
                              event.dataTransfer.effectAllowed = "move";
                              event.dataTransfer.setData("application/x-pingai-signal", item.id);
                              setStale(false);
                              setDrag(item);
                            },
                            onDragEnd: () => setDrag(undefined),
                          }
                    }
                  />
                ))}
                {!groups[lane].length && (
                  <div className="signal-drop">
                    {lane === "active"
                      ? tr("Drop here to resume", "拖到此处恢复")
                      : tr("Drop here to pause", "拖到此处暂停")}
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>
      {!!groups.ended.length && (
        <section className="signal-ended">
          <h2>
            {tr("Ended", "已结束")}
            <span>{groups.ended.length}</span>
          </h2>
          <div className="watch-grid">
            {groups.ended.map((item) => (
              <ServerSignal key={item.id} item={item} open={() => open(item)} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}
