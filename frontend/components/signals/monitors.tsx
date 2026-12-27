import { TrackingTable } from "./tracking-table";
import { useEffect, useState } from "react";
import { Crosshair, Radio, ArrowUpRight } from "lucide-react";
import { monitorGroups } from "../../lib/signals/monitors";
import type { Studio } from "../../lib/local/studio";
import { SignalCard } from "./signal-card";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";

export function WatchList({
  tracking,
  data,
  focus,
  query,
  ask,
}: {
  tracking: boolean;
  data: Pick<Studio, "signals" | "jobs">;
  focus: string;
  query: string;
  ask: () => void;
}) {
  const tr = useText(),
    { items, enabled, offline, loading, refresh } = useOps();
  const groups = monitorGroups(items, tracking ? "tracking" : "signals", query);
  const [filter, setFilter] = useState<keyof typeof groups>("all");
  const archive = tracking
    ? []
    : [
        ...data.signals.map((s) => ({
          id: s.id,
          title: s.symbol + " " + (s.direction === "rises" ? "↑" : "↓") + s.pct + "%",
          detail: "",
        })),
        ...data.jobs.map((j) => ({ id: j.id, title: j.title, detail: j.prompt })),
      ].filter((r) =>
        [r.title, r.detail].join(" ").toLowerCase().includes(query.trim().toLowerCase()),
      );
  const count = (key: keyof typeof groups) =>
    groups[key].length + (key === "all" || key === "ended" ? archive.length : 0);
  useEffect(() => {
    if (!focus || loading) return;
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(focus);
      if (!target) return;
      target.setAttribute("tabindex", "-1");
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "center" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focus, loading]);
  const Icon = tracking ? Crosshair : Radio;
  return (
    <section className="monitor">
      <div className="line monitor-tools">
        <div className="view-tabs" role="group" aria-label={tr("Status", "状态")}>
          {(
            [
              ["all", tr("All", "全部")],
              ["active", tr("Running", "运行中")],
              ["paused", tr("Paused", "已暂停")],
              ["ended", tr("Ended", "已结束")],
            ] as const
          ).map(([key, label]) => (
            <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {label}
              <span>{count(key)}</span>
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
      ) : count(filter) ? (
        tracking ? (
          <TrackingTable records={groups[filter]} />
        ) : (
          <>
            {!!groups[filter].length && (
              <div className="watch-grid" key={filter}>
                {groups[filter].map((item) => (
                  <SignalCard key={item.id} item={item} />
                ))}
              </div>
            )}
            {archive.length > 0 && (filter === "all" || filter === "ended") && (
              <section className="stack">
                <h2>{tr("Browser archive · inactive", "浏览器存档 · 未运行")}</h2>
                {archive.map((r) => (
                  <div className="card padded" key={r.id} id={"legacy-" + r.id}>
                    <b>{r.title}</b>
                    {r.detail && <p>{r.detail}</p>}
                  </div>
                ))}
              </section>
            )}
          </>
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
                    ? tr("No conditional orders", "暂无条件订单")
                    : tr("No signals yet", "暂无信号")}
            </h2>
            {!tracking && !query && filter === "all" && (
              <p>
                {tr(
                  "Ask PingAI for a price alert or scheduled briefing.",
                  "请 PingAI 设置价格提醒或定时报送简报。",
                )}
              </p>
            )}
          </div>
        )
      )}
    </section>
  );
}
