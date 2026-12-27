import { useEffect, useRef, type ReactNode } from "react";
import { signalLabel, signalStart } from "../../lib/signals/monitors";
import { Sheet } from "../workspace/panels";
import { ExternalLink, Pause, Play, RefreshCw, X } from "lucide-react";
import { command, itemName, type LinkItem, type WorkItem } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { useAction, useOps } from "../operations/operations";
import { CheckTime, Frequency, MonitorState } from "./monitor-meta";

export function ReportLinks({ links }: { links: LinkItem[] }) {
  const tr = useText();
  if (!links.length) return <small>{tr("No results", "暂无结果")}</small>;
  return (
    <div className="op-links">
      {links.map((link) => (
        <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer">
          {link.title} <ExternalLink size={12} />
        </a>
      ))}
    </div>
  );
}

export function SignalCard({
  id,
  title,
  state,
  frequency,
  start,
  created,
  expires,
  ongoing,
  source,
  open,
}: {
  id: string;
  title: string;
  state: string;
  frequency: ReactNode;
  start?: string;
  created?: string;
  expires?: string;
  ongoing?: boolean;
  source?: string;
  open: () => void;
}) {
  const tr = useText();
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      className="card op-card signal-card"
      id={id}
      data-state={state}
      onClick={open}
    >
      <span className="line">
        <strong>{title}</strong>
        <MonitorState state={state} />
      </span>
      <span className="line signal-schedule">
        <span>{source}</span>
        <span>{frequency || "—"}</span>
      </span>
      <span className="signal-period">
        <span>
          <small>{!start && created ? tr("Created", "创建时间") : tr("Started", "开始时间")}</small>
          <CheckTime time={start ?? created} />
        </span>
        <span>
          <small>{tr("Expires", "到期时间")}</small>
          {ongoing && !expires ? tr("No expiry", "长期") : <CheckTime time={expires} />}
        </span>
      </span>
    </button>
  );
}

function Schedule({ spec }: { spec: WorkItem["spec"] }) {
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

export function ServerSignal({ item, open }: { item: WorkItem; open: () => void }) {
  const { events } = useOps(),
    tr = useText();
  const { spec } = item;
  const label = signalLabel(item, itemName(item));
  const price = item.kind === "alert";
  const relative = spec.basis === "utc_open";
  return (
    <SignalCard
      id={"work-" + item.id}
      state={item.state}
      open={open}
      title={
        price
          ? label.title + (relative ? tr(" vs UTC open", " · 较 UTC 开盘") : "")
          : spec.query || spec.name || itemName(item)
      }
      source={
        price
          ? (label.market ?? tr("Price alert", "价格提醒"))
          : spec.source || tr("Research report", "研究报告")
      }
      frequency={<Schedule spec={spec} />}
      start={signalStart(item, events)}
      created={item.created}
      expires={item.result.expiresAt}
      ongoing={item.kind === "task"}
    />
  );
}

export function SignalDetails({
  item,
  close,
  highlight,
}: {
  item: WorkItem;
  close: () => void;
  highlight?: number;
}) {
  const tr = useText();
  const { events, notifications, offline } = useOps();
  const { act, busy, error } = useAction();
  const { spec, result, state, id } = item;
  const active = state === "active";
  const price = item.kind === "alert";
  const history = [
    ...new Map(
      [...notifications, ...events]
        .filter((e) => e.kind === item.kind && e.ref === id)
        .map((e) => [e.id, e]),
    ).values(),
  ].sort((a, b) => b.id - a.id);
  const start = signalStart(item, history);
  const selected = useRef<HTMLElement>(null);
  useEffect(() => {
    selected.current?.scrollIntoView({ block: "nearest" });
  }, [highlight]);
  const reports = history.filter((e) => e.detail.items);
  // The latest report is also stored on the task, even after it leaves the event feed.
  const latest = price ? undefined : (result.items ?? reports[0]?.detail.items);
  return (
    <Sheet title={price ? tr("Price alert", "价格提醒") : tr("Reports", "报告")} close={close}>
      <div className="sheet-body stack signal-reports">
        <h3>
          {itemName(item)} {spec.basis === "utc_open" && tr("from UTC open", "较 UTC 开盘")}
        </h3>
        <div className="line">
          <MonitorState state={state} />
          <Schedule spec={spec} />
        </div>
        <div className="signal-period">
          <span>
            <small>
              {!start && item.created ? tr("Created", "创建时间") : tr("Started", "开始时间")}
            </small>
            <CheckTime time={start ?? item.created} />
          </span>
          <span>
            <small>{tr("Expires", "到期时间")}</small>
            {item.kind === "task" && !result.expiresAt ? (
              tr("No expiry", "长期")
            ) : (
              <CheckTime time={result.expiresAt} />
            )}
          </span>
        </div>
        {active && (
          <small>
            {tr("Next check", "下次检查")} · <CheckTime time={item.due} />
          </small>
        )}
        {item.error && <small role="alert">{item.error}</small>}
        {(active || state === "paused") && (
          <div className="actions start">
            <button
              className="secondary"
              disabled={busy || offline}
              onClick={() => void act(() => command(item, active ? "pause" : "resume"))}
            >
              {active ? <Pause size={14} /> : <Play size={14} />}
              {active ? tr("Pause", "暂停") : tr("Resume", "恢复")}
            </button>

            <button
              className="subtle"
              disabled={busy || offline}
              onClick={() => void act(() => command(item, "cancel"))}
            >
              <X size={14} />
              {tr("Cancel", "取消")}
            </button>
            {!price && active && (
              <button
                className="subtle"
                disabled={busy || offline}
                onClick={() => void act(() => command(item, "run"))}
              >
                <RefreshCw size={14} />
                {tr("Run now", "立即运行")}
              </button>
            )}
          </div>
        )}
        {error && <small role="alert">{error}</small>}
        {offline && (
          <small role="alert">
            {tr("Sync interrupted. Data may be stale.", "同步中断，数据可能已过期。")}
          </small>
        )}
        {price ? (
          <>
            <div>
              {tr("Last price", "最近价格")} · {result.price != null ? "$" + result.price : "—"}{" "}
              {result.change != null && " (" + result.change + "%)"}
            </div>
            <div>
              {tr("Last check", "最近检查")} · <CheckTime time={result.checkedAt} />
            </div>
            {result.source && <small>{result.source}</small>}
            {history.map((e) => (
              <section
                key={e.id}
                ref={e.id === highlight ? selected : undefined}
                data-selected={e.id === highlight}
              >
                <CheckTime time={e.created} /> · {tr(e.title)}
              </section>
            ))}
          </>
        ) : latest ? (
          <>
            <section
              ref={reports[0]?.id === highlight && highlight != null ? selected : undefined}
              data-selected={highlight != null && reports[0]?.id === highlight}
            >
              <small>
                {tr("Latest", "最新")} {reports[0] && <CheckTime time={reports[0].created} />}{" "}
                {result.newCount != null && " · " + result.newCount + tr(" new", " 条新增")}
              </small>
              <ReportLinks links={latest} />
            </section>
            {reports.slice(1).map((e) => (
              <section
                key={e.id}
                ref={e.id === highlight ? selected : undefined}
                data-selected={e.id === highlight}
              >
                <small>
                  <CheckTime time={e.created} />
                </small>
                <ReportLinks links={e.detail.items!} />
              </section>
            ))}
          </>
        ) : (
          <small>{tr("No reports yet.", "暂无报告。")}</small>
        )}
      </div>
    </Sheet>
  );
}
