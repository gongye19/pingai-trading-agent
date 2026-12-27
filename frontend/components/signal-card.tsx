import { useState } from "react";
import { Sheet } from "./panels";
import { ExternalLink, Pause, Play, RefreshCw } from "lucide-react";
import { command, type LinkItem, type WorkItem } from "../lib/operations";
import { useText } from "./language";
import { useAction, useOps } from "./operations";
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
  const reports = events.filter((e) => e.ref === id && e.detail.items);
  // The latest report is also stored on the task, even after it leaves the event feed.
  const latest = result.items ?? reports[0]?.detail.items;
  return (
    <article className="card op-card signal-card" id={"work-" + id} data-state={state}>
      <header className="line">
        <strong>{spec.query || spec.name}</strong>
        <MonitorState state={state} />
      </header>
      <div className="line signal-schedule">
        <span>
          {spec.source}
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
      {(latest || active || state === "paused") && (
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
          {active && (
            <button
              className="subtle"
              disabled={busy || offline}
              onClick={() => void act(() => command(item, "run"))}
            >
              <RefreshCw size={14} />
              {tr("Run now", "立即运行")}
            </button>
          )}
          {latest && (
            <button
              type="button"
              className="subtle signal-open"
              aria-haspopup="dialog"
              onClick={() => show(true)}
            >
              {tr("Reports", "报告")}
              {result.newCount != null && result.newCount > 0 && (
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
