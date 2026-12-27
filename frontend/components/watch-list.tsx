import { TrackingTable } from "./tracking-table";
import { useState } from "react";
import { Crosshair, Radio, ArrowUpRight } from "lucide-react";
import { serverItems } from "../lib/operations";
import { WorkCard, useOps } from "./operations";
import { useText } from "./language";

export function WatchList({
  tracking,
  query,
  ask,
}: {
  tracking: boolean;
  query: string;
  ask: () => void;
}) {
  const tr = useText(),
    { items, enabled, offline, loading, refresh } = useOps();
  const [filter, setFilter] = useState("all");
  const records = serverItems(items, tracking ? "alert" : "task", query);
  const active = records.filter((x) => x.state === "active"),
    paused = records.filter((x) => x.state === "paused");
  const ended = records.filter((x) => !["active", "paused"].includes(x.state));
  const groups: Record<string, typeof records> = {
    all: [...active, ...paused, ...ended],
    active,
    paused,
    ended,
  };
  const Icon = tracking ? Crosshair : Radio;
  return (
    <section className="monitor">
      <div className="line monitor-tools">
        <div className="view-tabs" role="group" aria-label={tr("Status", "状态")}>
          {[
            ["all", tr("All", "全部")],
            ["active", tr("Running", "运行中")],
            ["paused", tr("Paused", "已暂停")],
            ["ended", tr("Ended", "已结束")],
          ].map(([key, label]) => (
            <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {label}
              <span>{groups[key].length}</span>
            </button>
          ))}
        </div>
        <button className="secondary" onClick={ask}>
          {tr("Ask PingAI", "询问 PingAI")} <ArrowUpRight size={15} />
        </button>
      </div>
      {offline && (
        <p role="alert">
          {tr("Sync interrupted. Data may be stale.", "同步中断，数据可能已过期。")}{" "}
          <button className="subtle" onClick={() => void refresh()}>
            {tr("Retry", "重试")}
          </button>
        </p>
      )}
      {loading ? (
        <p role="status">{tr("Loading…", "正在加载…")}</p>
      ) : groups[filter].length ? (
        tracking ? (
          <TrackingTable records={groups[filter]} />
        ) : (
          <div className="watch-grid" key={filter}>
            {groups[filter].map((item) => (
              <WorkCard key={item.id} item={item} />
            ))}
          </div>
        )
      ) : (
        !offline && (
          <div className="empty-surface">
            <Icon size={23} />
            <h2>
              {!enabled
                ? tr("Workspace offline", "工作区离线")
                : query || filter !== "all"
                  ? tr("No matches", "没有匹配的记录")
                  : tracking
                    ? tr("No conditions tracked", "还没有跟踪条件")
                    : tr("No scheduled research", "还没有定时研究")}
            </h2>
            {query || filter !== "all" ? null : (
              <p>
                {tracking
                  ? tr(
                      "Ask PingAI to notify you when an asset reaches a target price.",
                      "告诉 PingAI 要跟踪的资产、目标价格和提醒期限。",
                    )
                  : tr(
                      "Tell PingAI which sources to follow and when to send a briefing.",
                      "告诉 PingAI 要关注的来源和接收简报的时间。",
                    )}
              </p>
            )}
          </div>
        )
      )}
    </section>
  );
}
