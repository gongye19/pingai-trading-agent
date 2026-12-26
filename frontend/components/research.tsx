import { useText } from "./language";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  CalendarClock,
  Check,
  ChevronRight,
  Clock3,
  History,
  Newspaper,
  Pause,
  Pencil,
  Play,
  Radio,
  RefreshCw,
  Sparkles,
  Bell,
} from "lucide-react";
import {
  assets,
  interpret,
  marketOf,
  id,
  label,
  now,
  type Item,
  type Market,
  type Signal,
} from "../lib/demo";
import {
  sampleReport,
  type Job,
  type Commit,
  type Studio,
  type JobType,
  type Report,
  type Trial,
} from "../lib/studio";
import { Sheet } from "./panels";
import { Steps } from "./studio-ui";
import { Coin } from "./art";

function jobMarket(text: string, fallback: Market): Market {
  const { asset } = interpret(text);
  if (asset) return marketOf(asset);
  if (/crypto|protocol|digital assets|虚拟资产|数字资产|加密|协议/i.test(text)) return "crypto";
  if (/stocks|equities|earnings|美股|财报/i.test(text)) return "stocks";
  return fallback;
}
export function jobFrom(text: string): Job {
  const social = /\bX\b|twitter|推特/i.test(text);
  const news = /earnings|财报|protocol updates|协议更新/i.test(text);
  const type = social ? "social" : news ? "news" : "custom";
  return {
    id: id(),
    title: social ? "X topic monitor" : news ? "News briefing" : text.slice(0, 50),
    prompt: text,
    type,
    active: true,
    frequency: /weekly|每周/i.test(text)
      ? "Weekly · Mon"
      : /weekday|工作日/i.test(text)
        ? "Weekdays"
        : "Daily",
    time: "08:00",
    zone: "Hong Kong",
    delivery: "Only when the signal changes",
    reports: [],
    version: 1,
  };
}
function TaskIcon({ type }: { type: JobType }) {
  return (
    <span className={"task-icon " + type}>
      {type === "social" ? (
        <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M2 2h6.3l5.2 7.1L19.8 2H22l-7.5 8.5L22.6 22h-6.4l-5.8-7.9L3.5 22H1.2l8.1-9.3ZM5.2 3.7l11.9 16.6h2.3L7.4 3.7Z" />
        </svg>
      ) : type === "news" ? (
        <Newspaper size={17} />
      ) : (
        <Radio size={18} />
      )}
    </span>
  );
}
function schedule(j: Job, tr: ReturnType<typeof useText>) {
  return j.frequency === "Manual"
    ? tr("Manual")
    : tr(j.frequency) + " · " + j.time + " " + (j.zone === "Hong Kong" ? "HKT" : "ET");
}
function ResearchReport({ report }: { report: Report }) {
  const tr = useText();
  return (
    <div className="research-report stack">
      <div className="line">
        <span className="tag">{report.sources.length ? tr("Sample report") : tr("Needs data")}</span>
        <small>{tr(report.stamp)}</small>
      </div>
      <div>
        <h2>{tr(report.headline)}</h2>
        <p>{tr(report.text)}</p>
      </div>
      {!!report.sources.length && (
        <>
          {report.result.includes("baseline") && (
            <div className="sample-bars" aria-label={tr("Illustrative activity")}>
              {[8, 13, 11, 17, 14, 18, 29, 24, 21, 32, 36, 42].map((v, i) => (
                <i key={i} style={{ height: v * 2 + "px" }} />
              ))}
            </div>
          )}
          <details className="evidence">
            <summary>{tr("View sample evidence")}</summary>
            {report.sources.map((s) => (
              <p key={s}>{tr(s)}</p>
            ))}
          </details>
        </>
      )}
    </div>
  );
}

export function Signals({
  query,
  clearSearch,
  go,
  data,
  market,
  start,
  commit,
  experiment,
  focus,
  focusRun,
  unread,
  markRead,
  price,
}: {
  go: (path: string) => void;
  focus: string;
  query: string;
  clearSearch: () => void;
  focusRun?: number;
  unread: Item[];
  markRead: (e?: Item) => void;
  price: () => void;
  data: Studio;
  market: Market;
  start: (job: Job) => void;
  commit: Commit;
  experiment: (idea: string, job: Job, source: NonNullable<Trial["signalSource"]>) => void;
}) {
  const tr = useText();
  const [selected, select] = useState(focus || data.jobs[0].id);
  useEffect(() => {
    if (!focus) return;
    const frame = requestAnimationFrame(() => {
      const row = document.getElementById("alert-" + focus);
      row?.focus({ preventScroll: true });
      if (row) row.scrollIntoView({ block: "center" });
      else if (window.innerWidth <= 820)
        document.querySelector(".report-card")?.scrollIntoView({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focus]);
  const [history, setHistory] = useState(false);
  const [filter, change] = useState("All");
  // Reports are prepended. Keep the original run number stable when a task runs again.
  const [index, setIndex] = useState(() => {
    const count = data.jobs.find((j) => j.id === focus)?.reports.length ?? 0;
    return focusRun && focusRun <= count ? count - focusRun : 0;
  });
  const match = (...parts: string[]) =>
    parts.some((part) =>
      [part, tr(part)].some((value) => value.toLowerCase().includes(query.trim().toLowerCase())),
    );

  const visible = (active: boolean) => filter === "All" || active === (filter === "Active");
  const tasks = data.jobs.filter(
    (j) =>
      visible(j.active) &&
      match(j.title, j.prompt, schedule(j, tr), ...j.reports.flatMap((r) => [r.headline, r.text])),
  );
  const job = tasks.find((j) => j.id === selected) ?? tasks[0] ?? data.jobs[0];
  const report = job.reports[index] ?? job.reports[0];
  function update(next: Job, title: string) {
    commit(
      { jobs: data.jobs.map((j) => (j.id === next.id ? next : j)) },
      "signal",
      title,
      next.title + " · Local preview",
      undefined,
      next.market,
    );
  }
  function run() {
    const next = {
      ...sampleReport(job, (job.market ?? market) === "stocks", now()),
      version: job.version,
      createdAt: Date.now(),
    };
    update({ ...job, reports: [next, ...job.reports] }, "Preview recorded");
    setHistory(false);
    setIndex(0);
  }
  function toggle(s: Signal) {
    commit(
      { signals: data.signals.map((t) => (t.id === s.id ? { ...s, active: !s.active } : t)) },
      "signal",
      s.active ? "Signal paused" : "Signal resumed",
      label(s) + " · No strategy changes.",
      undefined,
      marketOf(s.symbol),
    );
  }
  const prices = data.signals.filter(
    (j) => visible(j.active) && match(j.symbol, assets[j.symbol].name, label(j)),
  );
  return (
    <div className="studio stack">
      {!!unread.length && (
        <details className="signal-inbox card">
          <summary>
            <Bell size={16} />
            {tr("Unread updates", "未读信号")} · {unread.length}
          </summary>
          <button className="subtle" onClick={() => markRead()}>
            {tr("Mark all as read", "全部标为已读")}
          </button>
          {unread.map((e) => (
            <button
              className="line"
              key={e.id}
              onClick={() => {
                if (e.signalRef) {
                  clearSearch();
                  change("All");
                  select(e.signalRef);
                  setIndex(0);
                  setHistory(false);
                }
                markRead(e);
              }}
            >
              <span>{tr(e.title)}</span>
              <small>{tr(e.time)}</small>
            </button>
          ))}
        </details>
      )}
      <div className="research-grid">
        <section className="card task-list">
          <div className="line section-title">
            <h2>{tr("My signals")}</h2>
            <div className="seg">
              {["All", "Active", "Paused"].map((f) => (
                <button
                  key={f}
                  aria-pressed={filter === f}
                  onClick={() => {
                    change(f);
                    setHistory(false);
                    setIndex(0);
                  }}
                >
                  {tr(f)}
                </button>
              ))}
            </div>
          </div>
          {!!tasks.length && <div className="eyebrow row-label">{tr("Research tasks")}</div>}
          {tasks.map((j) => (
            <button
              key={j.id}
              className="task-line"
              aria-pressed={j.id === job.id}
              onClick={() => {
                select(j.id);
                setHistory(false);
                setIndex(0);
                if (window.innerWidth <= 820)
                  document.querySelector(".report-card")?.scrollIntoView({ block: "start" });
              }}
            >
              <TaskIcon type={j.type} />
              <span>
                <b>{tr(j.title)}</b>
                <small>
                  <Clock3 size={12} />
                  {schedule(j, tr)}
                </small>
              </span>
              <span className={"status " + (j.active && j.type !== "custom" ? "running" : "")}>
                <i />
                {!j.active ? tr("Paused") : j.type === "custom" ? tr("Needs data") : tr("Active")}
              </span>
              <ChevronRight size={15} />
            </button>
          ))}
          <div className="line row-label">
            <span className="eyebrow">{tr("Price alerts")}</span>
            <button className="subtle" onClick={price}>
              <Bell /> {tr("Add alert")}
            </button>
          </div>
          {prices.map((s) => {
            const m = assets[s.symbol].move;
            return (
              <div key={s.id} id={"alert-" + s.id} tabIndex={-1} className="task-line price-line">
                <Coin asset={s.symbol} size={34} />
                <span>
                  <b>{tr(label(s))}</b>
                  <small>
                    {!s.active
                      ? tr("Paused")
                      : (s.direction === "drops" ? m <= -s.pct : m >= s.pct)
                        ? tr("Triggered")
                        : tr("Watching")}{" "}
                    {tr("· From open")}
                  </small>
                </span>
                <strong className={m < 0 ? "neg" : "pos"}>
                  {m > 0 ? "+" : ""}
                  {m}%
                </strong>
                <button
                  className="icon-btn"
                  aria-label={(s.active ? tr("Pause ") : tr("Resume ")) + label(s)}
                  onClick={() => toggle(s)}
                >
                  {s.active ? <Pause /> : <Play />}
                </button>
              </div>
            );
          })}
          {!prices.length && !tasks.length && <p className="empty">{tr("No signals in this view.")}</p>}
        </section>
        {!tasks.length ? (
          <section className="card empty">
            <Radio />
            <p>{tr("Select a filter with research tasks to view a report.")}</p>
          </section>
        ) : (
          <section className="card padded stack report-card">
            <div className="line">
              <span className="eyebrow">{history ? tr("Run history") : tr("Research task")}</span>
              <button className="subtle" onClick={() => setHistory(!history)}>
                <History />
                {history ? tr("Back to report") : tr("History")}
              </button>
            </div>
            <div className="entity">
              <TaskIcon type={job.type} />
              <div>
                <h2>{tr(job.title)}</h2>
                <small>
                  v{job.version} · {job.active ? schedule(job, tr) : tr("Paused")}
                </small>
              </div>
            </div>
            {job.sessionId && data.sessions?.some((s) => s.id === job.sessionId) && (
              <button className="subtle" onClick={() => go("chat/" + job.sessionId)}>
                {tr("Source chat", "来源对话")}
              </button>
            )}
            {job.noteId && data.notes.some((n) => n.id === job.noteId) && (
              <button className="subtle" onClick={() => go("notebook/" + job.noteId)}>
                {tr("Source note", "来源笔记")}
              </button>
            )}
            {history ? (
              <div className="run-list">
                {job.reports.map((r, i) => (
                  <button
                    className="line"
                    key={i}
                    onClick={() => {
                      setIndex(i);
                      setHistory(false);
                    }}
                  >
                    <span>
                      <b>{tr(r.result)}</b>
                      <small>{tr(r.stamp)}</small>
                    </span>
                    <ChevronRight size={16} />
                  </button>
                ))}
              </div>
            ) : (
              <>
                {index > 0 && report && (
                  <small className="job-meta">
                    {tr("Historical report", "历史报告")} ·{" "}
                    {report.version ? "v" + report.version + " · " : ""}
                    {tr(report.stamp)}
                  </small>
                )}
                <p className="instructions">{tr(report?.prompt ?? job.prompt)}</p>
                <small className="job-meta">
                  <Bell size={13} />
                  {tr(job.delivery)} {tr("· Local demo")}
                </small>
                <div className="actions start">
                  <button className="secondary" onClick={run}>
                    <RefreshCw />
                    {tr("Run preview")}
                  </button>
                  <button className="secondary" onClick={() => start(job)}>
                    <Pencil />
                    {tr("Edit")}
                  </button>
                  <button
                    className="secondary"
                    onClick={() =>
                      update(
                        { ...job, active: !job.active },
                        job.active ? "Task paused" : "Task resumed",
                      )
                    }
                  >
                    {job.active ? <Pause /> : <Play />}
                    {job.active ? tr("Pause") : tr("Resume")}
                  </button>
                </div>
                {report && <ResearchReport report={report} />}
                <button
                  className="subtle"
                  onClick={() =>
                    experiment(
                      tr(
                        "Test whether this research signal predicts future returns: ",
                        "验证这条研究信号能否预测未来回报。研究任务为",
                      ) + (report?.prompt ?? job.prompt),
                      job,
                      {
                        id: job.id,
                        title: job.title,
                        version: report
                          ? (report.version ??
                            (report.prompt === job.prompt && index === 0 ? job.version : undefined))
                          : job.version,
                        stamp: report?.stamp,
                        run: report ? job.reports.length - index : undefined,
                      },
                    )
                  }
                >
                  {tr("Explore in Experiments")} <ArrowRight />
                </button>
              </>
            )}
          </section>
        )}
      </div>
      <small className="demo-foot">
        <CalendarClock size={14} />
        {tr("Schedules and previews are saved locally. No background collection or notifications.")}
      </small>
    </div>
  );
}

export function JobEditor({
  initial,
  stock,
  close,
  save,
}: {
  initial: Job;
  stock: boolean;
  close: () => void;
  save: (job: Job) => void;
}) {
  const tr = useText();
  const [job, set] = useState(initial);
  const [preview, show] = useState(false);
  const [stage, stageTo] = useState(initial.prompt ? 1 : 0);
  const edit = initial.reports.length > 0;
  const patch = (v: Partial<Job>) => set({ ...job, ...v });
  const scope = jobMarket(job.prompt, job.market ?? (stock ? "stocks" : "crypto"));
  const report = sampleReport(job, scope === "stocks", "Preview");
  return (
    <Sheet title={edit ? tr("Edit signal") : tr("New signal")} close={close} key={stage}>
      <form
        className="sheet-body stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (!stage) {
            if (!job.prompt.trim()) return;
            set(jobFrom(job.prompt.trim()));
            stageTo(1);
            return;
          }
          if (!preview) {
            show(true);
            stageTo(2);
            return;
          }
          save({
            ...job,
            market: scope,
            version: initial.version + Number(edit),
            reports: [
              {
                ...report,
                version: initial.version + Number(edit),
                stamp: now(),
                createdAt: Date.now(),
              },
              ...job.reports,
            ],
          });
        }}
      >
        <Steps labels={["Describe", "Schedule", "Preview"]} index={stage} />
        {!preview ? (
          <>
            <label>
              {tr("What should PingAI research?")}{" "}
              <textarea
                data-idea="signals"
                autoFocus
                rows={4}
                required
                maxLength={1500}
                value={job.prompt}
                onChange={(e) => patch({ prompt: e.target.value })}
                placeholder={tr("Every morning, find new trends on X and compare them with last week…")}
              />
            </label>
            {!stage ? (
              <>
                <div className="stack">
                  {[
                    "Every morning, find emerging topics on X and summarize the evidence.",
                    stock
                      ? tr("Summarize new earnings reports on weekdays.")
                      : tr("Check protocol updates every week."),
                  ].map((q) => (
                    <button
                      className="suggestion-row"
                      type="button"
                      key={q}
                      onClick={() => set(jobFrom(tr(q)))}
                    >
                      <Sparkles size={15} />
                      {tr(q)}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <>
                <label>
                  {tr("Task name")}{" "}
                  <input
                    required
                    maxLength={72}
                    value={job.title}
                    onChange={(e) => patch({ title: e.target.value })}
                  />
                </label>
                <label>
                  {tr("Source preview")}{" "}
                  <select value={job.type} onChange={(e) => patch({ type: e.target.value as JobType })}>
                    <option value="social">{tr("X · Sample posts")}</option>
                    <option value="news">{tr("News · Sample releases")}</option>
                    <option value="custom">{tr("Other · Needs a source")}</option>
                  </select>
                </label>
                <div className="two-fields">
                  <label>
                    {tr("Frequency")}{" "}
                    <select value={job.frequency} onChange={(e) => patch({ frequency: e.target.value })}>
                      {["Daily", "Weekdays", "Weekly · Mon", "Weekly · Fri", "Manual"].map((f) => (
                        <option key={f} value={f}>
                          {tr(f)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {tr("Time")}{" "}
                    <input
                      type="time"
                      required
                      value={job.time}
                      onChange={(e) => patch({ time: e.target.value })}
                    />
                  </label>
                </div>
                <label>
                  {tr("Time zone")}{" "}
                  <select value={job.zone} onChange={(e) => patch({ zone: e.target.value })}>
                    <option value="Hong Kong">{tr("Hong Kong")}</option>
                    <option value="New York">{tr("New York")}</option>
                  </select>
                </label>
                <label>
                  {tr("Notify me")}{" "}
                  <select value={job.delivery} onChange={(e) => patch({ delivery: e.target.value })}>
                    <option value="Only when the signal changes">
                      {tr("Only when the signal changes")}
                    </option>
                    <option value="After each run">{tr("After each run")}</option>
                    <option value="Keep in history only">{tr("Keep in history only")}</option>
                  </select>
                </label>
              </>
            )}
            <button disabled={!job.prompt.trim() || (!!stage && !job.title.trim())} className="primary">
              {stage ? tr("Preview task") : tr("Continue")} <ArrowRight />
            </button>
          </>
        ) : (
          <>
            <div className="entity">
              <TaskIcon type={job.type} />
              <h2>{tr(job.title)}</h2>
            </div>
            <p>{job.prompt}</p>
            <div className="summary">
              <div>
                <span>{tr("Schedule")}</span>
                {schedule(job, tr)}
              </div>
              <div>
                <span>{tr("Delivery")}</span>
                {tr(job.delivery)}
              </div>
            </div>
            <details className="evidence" open>
              <summary>{tr("Proposed workflow")}</summary>
              <ol className="trail">
                {(job.type === "social"
                  ? [
                      "Collect posts in the approved scope",
                      "Remove reposts and group related topics",
                      "Compare unique authors with a 7-day baseline",
                      "Summarize changes with supporting posts",
                    ]
                  : job.type === "news"
                    ? [
                        "Read authorized releases",
                        "Compare with previous disclosures",
                        "Flag changes and include sources",
                      ]
                    : ["Check source access", "Define a verifiable output"]
                ).map((step) => (
                  <li key={step}>
                    <ChevronRight />
                    {tr(step)}
                  </li>
                ))}
              </ol>
            </details>
            <ResearchReport report={report} />
            <p className="hint">
              {tr(
                "Example format only. No live source, paid requests or background runs. Your task will be saved locally.",
              )}
            </p>
            <div className="actions">
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  show(false);
                  stageTo(1);
                }}
              >
                {tr("Back")}
              </button>
              <button className="primary">
                <Check />
                {edit ? tr("Save changes") : tr("Save signal")}
              </button>
            </div>
          </>
        )}
      </form>
    </Sheet>
  );
}
