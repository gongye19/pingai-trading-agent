import { useState } from "react";
import { Sheet } from "../workspace/panels";
import { ExternalLink, Pause, Play, RefreshCw, X } from "lucide-react";
import { command, itemName, type LinkItem, type WorkItem } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { useAction, useOps } from "../operations/operations";
import { CheckTime, Frequency, MonitorState } from "./monitor-meta";

function ReportLinks({ links }: { links: LinkItem[] }) {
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

export function SignalCard({ item }: { item: WorkItem }) {
  const tr = useText();
  const [open, show] = useState(false);
  const { events, offline } = useOps();
  const { act, busy, error } = useAction();
  const { spec, result, state, id } = item;
  const active = state === "active";
  const price = item.kind === "alert";
  const history = events.filter((e) => e.kind === item.kind && e.ref === id);
  const reports = history.filter((e) => e.detail.items);
  // The latest report is also stored on the task, even after it leaves the event feed.
  const latest = price ? undefined : (result.items ?? reports[0]?.detail.items);
  return (
    <article className="card op-card signal-card" id={"work-" + id} data-state={state}>
      <header className="line">
        <strong>{price ? itemName(item) : spec.query || spec.name}</strong>
        <MonitorState state={state} />
      </header>
      <div className="line signal-schedule">
        <span>
          {price
            ? spec.basis === "utc_open"
              ? tr("From UTC open", "较 UTC 开盘")
              : tr("Price alert", "价格提醒")
            : spec.source}
          {spec.dailyAt
            ? " · " + spec.dailyAt + " " + (spec.zone ?? "")
            : spec.interval != null && (
                <>
                  {" "}
                  · <Frequency seconds={spec.interval} />
                </>
              )}
        </span>
        {active && (
          <small>
            {tr("Next", "下次")} <CheckTime time={item.due} />
          </small>
        )}
      </div>
      {open && price && (
        <Sheet title={tr("Price alert", "价格提醒")} close={() => show(false)}>
          <div className="sheet-body stack signal-reports">
            <h3>
              {itemName(item)} {spec.basis === "utc_open" && tr("from UTC open", "较 UTC 开盘")}
            </h3>
            <MonitorState state={state} />
            <div>
              {tr("Last price", "最近价格")} · {result.price != null ? "$" + result.price : "—"}{" "}
              {result.change != null && " (" + result.change + "%)"}
            </div>
            <div>
              {tr("Last check", "最近检查")} · <CheckTime time={result.checkedAt} />
            </div>
            {result.expiresAt && (
              <div>
                {tr("Expires", "到期时间")} · <CheckTime time={result.expiresAt} />
              </div>
            )}
            {result.source && <small>{result.source}</small>}
            {history.map((e) => (
              <div key={e.id}>
                <CheckTime time={e.created} /> · {tr(e.title)}
              </div>
            ))}
          </div>
        </Sheet>
      )}
      {open && latest && (
        <Sheet title={tr("Reports", "报告")} close={() => show(false)}>
          <div className="sheet-body signal-reports">
            <h3>{spec.query || spec.name}</h3>
            <section>
              <small>
                {tr("Latest", "最新")} {reports[0] && <CheckTime time={reports[0].created} />}
              </small>
              <ReportLinks links={latest} />
            </section>
            {reports.slice(1).map((e) => (
              <section key={e.id}>
                <small>
                  <CheckTime time={e.created} />
                </small>
                <ReportLinks links={e.detail.items!} />
              </section>
            ))}
          </div>
        </Sheet>
      )}
      {item.error && <small role="alert">{item.error}</small>}
      {(price || latest || active || state === "paused") && (
        <div className="actions start">
          {(active || state === "paused") && (
            <button
              className="secondary"
              disabled={busy || offline}
              onClick={() => void act(() => command(item, active ? "pause" : "resume"))}
            >
              {active ? <Pause size={14} /> : <Play size={14} />}
              {active ? tr("Pause", "暂停") : tr("Resume", "恢复")}
            </button>
          )}
          {price && (active || state === "paused") && (
            <button
              className="subtle"
              disabled={busy || offline}
              onClick={() => void act(() => command(item, "cancel"))}
            >
              <X size={14} />
              {tr("Cancel", "取消")}
            </button>
          )}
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
          {(price || latest) && (
            <button
              type="button"
              className="subtle signal-open"
              aria-haspopup="dialog"
              onClick={() => show(true)}
            >
              {price ? tr("Details", "详情") : tr("Reports", "报告")}
              {!price && result.newCount != null && result.newCount > 0 && (
                <span>
                  {result.newCount}
                  {tr(" new", " 条新增")}
                </span>
              )}
            </button>
          )}
        </div>
      )}
      {error && <small role="alert">{error}</small>}
    </article>
  );
}
