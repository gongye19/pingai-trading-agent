import { filterTracking, noFilters } from "../../lib/signals/tracking-filters";
import { TrackingFilters } from "./tracking-filters";
import { Field } from "./monitor-meta";
import { TrackingTable } from "./tracking-table";
import { useEffect, useState } from "react";
import { Crosshair, Radio, ArrowUpRight } from "lucide-react";
import { monitorGroups } from "../../lib/signals/monitors";
import type { Studio } from "../../lib/local/studio";
import { Sheet } from "../workspace/panels";
import { ServerSignal, SignalCard, SignalDetails } from "./signal-card";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";

export function WatchList({
  tracking,
  data,
  focus,
  eventId,
  query,
  clearSearch,
  ask,
}: {
  tracking: boolean;
  data: Pick<Studio, "signals" | "jobs">;
  focus: string;
  eventId?: number;
  query: string;
  clearSearch: () => void;
  ask: () => void;
}) {
  const tr = useText(),
    { items, enabled, offline, loading, refresh } = useOps();
  const groups = monitorGroups(items, tracking ? "tracking" : "signals", query);
  const [filter, setFilter] = useState<keyof typeof groups>("all");
  const [fields, setFields] = useState(noFilters);
  const filtered = !!query.trim() || Object.values(fields).some((values) => values.length > 0);
  const rows = tracking ? filterTracking(groups.all, fields) : [];
  const archive = tracking
    ? []
    : [
        ...data.signals.map((s) => ({
          id: s.id,
          title: s.symbol + " " + (s.direction === "rises" ? "↑" : "↓") + s.pct + "%",
          detail: "",
          frequency: "",
          reports: [],
        })),
        ...data.jobs.map((j) => ({
          id: j.id,
          title: j.title,
          detail: j.prompt,
          frequency: [tr(j.frequency), j.time, j.zone].filter(Boolean).join(" "),
          reports: j.reports,
        })),
      ].filter((r) =>
        [r.title, r.detail].join(" ").toLowerCase().includes(query.trim().toLowerCase()),
      );
  const [selected, select] = useState(focus);
  const remote = groups.all.find((item) => "work-" + item.id === selected);
  const local = archive.find((item) => "legacy-" + item.id === selected);
  const [highlight, setHighlight] = useState(eventId);
  const close = () => {
    select("");
    setHighlight(undefined);
  };
  const count = (key: keyof typeof groups) =>
    groups[key].length + (key === "all" || key === "ended" ? archive.length : 0);
  useEffect(() => {
    if (!focus || loading) return;
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(focus);
      if (!target) return;
      if (!document.querySelector("dialog[open]")) target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "center" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focus, loading, tracking]);
  const Icon = tracking ? Crosshair : Radio;
  return (
    <section className="monitor">
      <div className="line monitor-tools">
        {tracking ? (
          <TrackingFilters
            records={query.trim() ? monitorGroups(items, "tracking", "").all : groups.all}
            filters={fields}
            count={rows.length}
            loading={loading}
            filtered={filtered}
            change={setFields}
            clear={() => {
              setFields(noFilters);
              clearSearch();
            }}
          />
        ) : (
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
        )}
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
      ) : (tracking ? rows.length : count(filter)) ? (
        tracking ? (
          <TrackingTable records={rows} open={(item) => select("work-" + item.id)} />
        ) : (
          <>
            {!!groups[filter].length && (
              <div className="watch-grid" key={filter}>
                {groups[filter].map((item) => (
                  <ServerSignal key={item.id} item={item} open={() => select("work-" + item.id)} />
                ))}
              </div>
            )}
            {archive.length > 0 && (filter === "all" || filter === "ended") && (
              <section className="stack">
                <h2>{tr("Browser archive · inactive", "浏览器存档 · 未运行")}</h2>
                <div className="watch-grid">
                  {archive.map((r) => (
                    <SignalCard
                      key={r.id}
                      id={"legacy-" + r.id}
                      title={r.title}
                      source={tr("Browser archive", "浏览器存档")}
                      state="inactive"
                      frequency={r.frequency}
                      open={() => select("legacy-" + r.id)}
                    />
                  ))}
                </div>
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
                : filtered || filter !== "all"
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
      {remote && (
        <SignalDetails key={remote.id} highlight={highlight} item={remote} close={close} />
      )}
      {local && (
        <Sheet title={tr("Browser archive", "浏览器存档")} close={close}>
          <div className="sheet-body stack signal-reports">
            <Field label={tr("Monitor", "监控内容")}>{local.title}</Field>
            <Field label={tr("Frequency", "频率")}>{local.frequency || "—"}</Field>
            {local.detail && <Field label={tr("Details", "详情")}>{local.detail}</Field>}
            {local.reports.map((report, i) => (
              <section key={i}>
                <small>{report.stamp}</small>
                <h4>{report.headline}</h4>
                <p>{report.text}</p>
                <p>{report.result}</p>
                {report.sources.map((source, index) => (
                  <small key={index}>{source} </small>
                ))}
              </section>
            ))}
          </div>
        </Sheet>
      )}
    </section>
  );
}
