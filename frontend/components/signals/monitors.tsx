import { MarketExamples } from "../shared/market-examples";
import { filterTracking, noFilters } from "../../lib/signals/tracking-filters";
import { TrackingFilters } from "./tracking-filters";
import { Field } from "./monitor-meta";
import { TrackingTable } from "./tracking-table";
import { useEffect, useState } from "react";
import { Crosshair, Radio, ArrowUpRight } from "lucide-react";
import { monitorGroups } from "../../lib/signals/monitors";
import type { Studio } from "../../lib/local/studio";
import { Sheet } from "../workspace/panels";
import { SignalBoard } from "./signal-board";
import { SignalCard, SignalDetails } from "./signal-card";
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
    { items, enabled, offline, loading, refresh, researchOnly } = useOps();
  const groups = monitorGroups(items, tracking ? "tracking" : "signals", query);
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
  if (tracking && researchOnly) return null;
  if (researchOnly && enabled && !offline && !loading && !archive.length &&
      !monitorGroups(items, "signals", "").all.length)
    return (
      <section className="monitor">
        <div className="line monitor-tools">
          <small>{tr("Past price moves · no active alerts", "历史价格变化 · 未开启提醒")}</small>
          <button className="secondary" onClick={ask}>{tr("Ask PingAI", "询问 PingAI")} <ArrowUpRight size={15} /></button>
        </div>
        <MarketExamples kind="signals" query={query} />
      </section>
    );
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
          <small>
            {tr(
              "Drag a signal to pause or resume it, or open it for more options.",
              "拖动信号可暂停或恢复，点击可查看详情。",
            )}
          </small>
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
      ) : (tracking ? rows.length : groups.all.length || archive.length || (enabled && !offline && !filtered)) ? (
        tracking ? (
          <TrackingTable records={rows} open={(item) => select("work-" + item.id)} />
        ) : (
          <>
            <SignalBoard groups={groups} open={(item) => select("work-" + item.id)} />
            {archive.length > 0 && (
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
                : filtered
                  ? tr("No matches", "没有匹配的记录")
                  : tracking
                    ? tr("No conditional orders", "暂无条件订单")
                    : tr("No signals yet", "暂无信号")}
            </h2>
            {!tracking && !query && (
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
            <Field label={tr("Signal name", "信号名称")}>{local.title}</Field>
            <Field label={tr("Frequency", "频率")}>{local.frequency || "—"}</Field>
            {local.detail && <Field label={tr("Content", "内容")}>{local.detail}</Field>}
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
