import { TradeChart } from "./trade-chart";
import { useText } from "./language";
import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FlaskConical,
  GitBranch,
  Play,
  Search,
  Sparkles,
} from "lucide-react";
import {
  id,
  interpret,
  marketOf,
  now,
  money,
  symbols,
  type Asset,
  type Market,
  type Rule,
} from "../lib/demo";
import {
  refine,
  outcomeStats,
  bases,
  describe,
  newTrial,
  periodName,
  simulate,
  trialTape,
  trialTitle,
  windows,
  type Trial,
  type Studio,
  type Paper,
} from "../lib/studio";
import { Mark, Coin } from "./art";
import { IdeaBox, Steps } from "./studio-ui";
import { Plot } from "./performance";

export function propose(idea: string, market: Market) {
  const t = newTrial(idea, market === "stocks");
  const parsed = interpret(idea);
  // Missing sizing is an explicit proposal that must still be reviewed.
  const candidate = parsed.rule ?? interpret(idea + " $100").rule;
  if (
    candidate &&
    !/earnings|unless|negative|sentiment|announcement|if news|report|新闻|财报|情绪|热点/i.test(idea)
  )
    t.rule = candidate;
  if (parsed.asset) t.stock = marketOf(parsed.asset) === "stocks";
  if (/5 (days|sessions)|5天|五天/.test(idea)) t.basis = "5 sessions ago";
  if (/high|高点/i.test(idea)) t.basis = "20-session high";
  if (/6 months|半年/i.test(idea)) t.window = 180;
  if (/30 days|30天/i.test(idea)) t.window = 30;
  const parsedSettings = refine(t, idea);
  return parsedSettings ? { ...parsedSettings, replies: [] } : t;
}

function ExperimentCard({
  trial: t,
  published,
  open,
}: {
  trial: Trial;
  published: boolean;
  open: (t: Trial) => void;
}) {
  const tr = useText();
  const run = t.state === "Completed" && t.rule ? (t.result ?? simulate(t)) : undefined;
  const points = run?.points ?? [];
  const floor = Math.min(...points);
  const span = Math.max(...points) - floor || 1;
  return (
    <button className="card lab-row" data-experiment={t.id} onClick={() => open(t)}>
      <span className="line">
        <span className="entity">
          {t.rule ? <Coin asset={t.rule.symbol} size={29} /> : <FlaskConical size={20} />}
          <small>
            {t.rule?.symbol ?? tr("Research", "研究")} · {tr(t.date)}
          </small>
        </span>
        <span className={"status " + (published ? "published" : run ? "running" : "")}>
          <i />
          {published ? tr("Published") : tr(t.state)}
        </span>
      </span>
      <b>{tr(trialTitle(t))}</b>
      <small>
        {t.parent ? tr("Revision · ") : ""}
        {t.rule ? tr(describe(t)) : tr("Research idea")}
      </small>
      <span className="line lab-metrics">
        {run ? (
          <>
            <span>
              <small>
                {tr("Net P&L")} · {tr(periodName(t.window))}
              </small>
              <strong className={run.net < 0 ? "neg" : "pos"}>{money(run.net, true)}</strong>
            </span>
            <svg viewBox="0 0 116 40" aria-hidden="true" className={run.net < 0 ? "neg" : "pos"}>
              <polyline
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinejoin="round"
                points={points
                  .map(
                    (y, i) =>
                      ((i * 114) / (points.length - 1) + 1).toFixed(2) +
                      "," +
                      (37 - (34 * (y - floor)) / span).toFixed(2),
                  )
                  .join(" ")}
              />
            </svg>
          </>
        ) : (
          <small>
            {t.outcome
              ? tr("Observations", "观察样本") + " · " + (outcomeStats(t.outcome)?.count ?? 0)
              : tr("No backtest yet", "尚未回测")}
          </small>
        )}
      </span>
      {run && (
        <span className="line lab-foot">
          <small>
            {run.fills.length} {tr("buys")}
          </small>
          <small>
            {tr("Max drawdown")} {run.drawdown.toFixed(2)}%
          </small>
        </span>
      )}
    </button>
  );
}

export function Experiments({
  data,
  market,
  open,
}: {
  data: Studio;
  market: Market;
  open: (t: Trial) => void;
}) {
  const tr = useText();
  const [search, find] = useState(""),
    [filter, set] = useState("All");
  const stock = market === "stocks";
  const list = data.trials.filter(
    (t) =>
      !t.archived &&
      (trialTitle(t) + " " + t.idea).toLowerCase().includes(search.toLowerCase()) &&
      (filter === "All" ||
        (filter === "Published" ? data.strategies.some((s) => s.trialId === t.id) : t.state === filter)),
  );
  return (
    <div className="studio stack">
      <IdeaBox
        submit={(q) => open(propose(q, market))}
        examples={
          stock
            ? [
                "Buy Google every time it drops 3%",
                "Buy NVDA when it rises 2%",
                "Does an earnings beat matter?",
              ]
            : ["Buy ETH every time it drops 3%", "Buy BTC when it rises 2%", "Test a sentiment reversal"]
        }
      />
      <section className="lab-list">
        <div className="line section-title">
          <h2>{tr("Experiment history")}</h2>
          <label className="lab-search">
            <Search size={15} />
            <input
              aria-label={tr("Search experiments")}
              placeholder={tr("Search experiments")}
              value={search}
              onChange={(e) => find(e.target.value)}
            />
          </label>
        </div>
        <div className="filter-row">
          {["All", "Completed", "Draft", "Published"].map((f) => (
            <button key={f} aria-pressed={filter === f} onClick={() => set(f)}>
              {tr(f)}
            </button>
          ))}
        </div>
        <div className="experiment-cards">
          {list.map((t) => (
            <ExperimentCard
              key={t.id}
              trial={t}
              published={data.strategies.some((s) => s.trialId === t.id)}
              open={open}
            />
          ))}
        </div>
        {!list.length && <p className="empty">{tr("No experiments match these filters.")}</p>}
      </section>
      <small className="demo-foot">
        <FlaskConical size={14} />
        {tr(
          "Local experiments use synthetic prices. Each new run keeps its own assumptions and results.",
        )}
      </small>
    </div>
  );
}

function Plan({ t }: { t: Trial }) {
  const tr = useText();
  return (
    <div className="summary">
      <div>
        <span>{tr("Trigger")}</span>
        <strong>{tr(describe(t))}</strong>
      </div>
      <div>
        <span>{tr("History")}</span>
        {tr(periodName(t.window))} {tr("· Synthetic")}
      </div>
      <div>
        <span>{tr("Buy")}</span>
        {money(t.rule!.amount)} {tr("at next open")}
      </div>
      <div>
        <span>{tr("Starting cash")}</span>
        {money(t.capital)}
      </div>
      <div>
        <span>{tr("Exit")}</span>
        {t.hold ? tr("After " + t.hold + " sessions", t.hold + " 个交易日后") : tr("Hold to end")}
      </div>
    </div>
  );
}
export function TrialReport({ t }: { t: Trial }) {
  const tr = useText();
  const [short, set] = useState(false);
  const window = short ? 30 : t.window;
  const { run, candles } = trialTape(t, short);
  return (
    <div className="trial-report">
      <div className="line">
        <b>{tr("Backtest P&L")}</b>
        {t.window !== 30 && (
          <div className="seg">
            {[false, true].map((s) => (
              <button type="button" key={String(s)} aria-pressed={short === s} onClick={() => set(s)}>
                {s ? tr("30 days") : tr(periodName(t.window))}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="results">
        <b className={run.net < 0 ? "neg" : "pos"}>{money(run.net, true)}</b>
        <span>
          {((run.net / t.capital) * 100).toFixed(2)}
          {tr("% return")}
        </span>
      </div>
      <TradeChart key={t.id + window} symbol={t.rule!.symbol} candles={candles} />
      <details className="evidence">
        <summary>{tr("Backtest P&L")}</summary>
        <Plot key={window} points={run.points} period="30D" asOf={0} compact sampleDays={window} />
      </details>
      <div className="stats">
        <div>
          <small>{tr("Buys")}</small>
          <b>{run.fills.length}</b>
        </div>
        <div>
          <small>{tr("Max drawdown")}</small>
          <b>{run.drawdown.toFixed(2)}%</b>
        </div>
        <div>
          <small>{tr("Open lots")}</small>
          <b>{run.open}</b>
        </div>
      </div>
      {run.fills.length === 0 && (
        <p className="hint">{tr("No fills in this window. Check the trigger and available cash.")}</p>
      )}
      <small>
        {run.exits} {tr("exits ·")} {run.skipped} {tr("skipped for cash")}{" "}
        {run.pending ? tr(" · Last entry pending") : ""}
      </small>
      <small>
        {tr(
          "Synthetic daily prices · No fees, slippage or exchange calendar. Open positions marked at the final close.",
        )}
      </small>
    </div>
  );
}

export function ExperimentPage({
  requestPublish = false,
  initial,
  market,
  data,
  record,
  publish,
  go,
}: {
  requestPublish?: boolean;
  initial: Trial;
  market: Market;
  data: Studio;
  record: (t: Trial) => void;
  publish: (s: Paper) => void;
  go: (s: string) => void;
}) {
  const tr = useText();
  const [t, set] = useState<Trial>(() =>
    initial.state === "Cancelled" ? { ...initial, parent: initial.id, id: "", state: "Draft" } : initial,
  );
  const canPublish =
    t.state === "Completed" &&
    !!t.rule &&
    !t.archived &&
    !data.strategies.some((s) => s.trialId === t.id) &&
    (t.result ?? simulate(t)).fills.length > 0;
  const [step, move] = useState(
    requestPublish && canPublish ? 5 : t.state === "Completed" ? 4 : t.idea ? 1 : 0,
  );
  const [name, rename] = useState(() => {
    let candidate = t.rule?.name ?? "";
    for (let n = 2; data.strategies.some((s) => s.name === candidate); n++)
      candidate = t.rule?.name + " " + n;
    return candidate;
  });
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [step]);
  const [approved, approve] = useState(false);
  const [clarify, update] = useState("");
  const [warning, warn] = useState("");
  const [parsedIdea, remember] = useState(initial.idea);
  const stats = outcomeStats(t.outcome ?? "");
  const patch = (v: Partial<Trial>) => set({ ...t, ...v });
  const alter = (v: Partial<Rule>) => patch({ rule: { ...t.rule!, ...v } });
  const existing = data.strategies.find((s) => s.trialId === t.id);
  const parent = data.trials.find((r) => r.id === t.parent);
  function store(state: Trial["state"]) {
    const proposal = step === 0 && !t.rule ? propose(t.idea, market) : undefined;
    const next = {
      ...t,
      ...(proposal ? { rule: proposal.rule, stock: proposal.stock } : {}),
      id: (t.state === "Draft" || t.state === "Needs data") && t.id ? t.id : id(),
      state,
      date: now(),
      result: state === "Completed" && t.rule ? simulate(t) : undefined,
      recent: state === "Completed" && t.rule && t.window !== 30 ? simulate(t, 30) : undefined,
    };
    record(next);
    set(next);
    return next;
  }
  function revise() {
    set({
      ...t,
      archived: false,
      id: "",
      result: undefined,
      recent: undefined,
      parent: t.id,
      state: "Draft",
    });
    update("");
    warn("");
    approve(false);
    move(0);
  }
  useEffect(() => {
    if (step !== 3) return;
    const timer = setTimeout(() => {
      store("Completed");
      move(4);
    }, 950);
    return () => clearTimeout(timer);
  }, [step]);

  const r = t.rule;

  const result = step === 4 && !!r;
  if (t.archived && !result)
    return (
      <section className="card padded stack">
        <h1>{trialTitle(t)}</h1>
        <p>{t.idea}</p>
        <small>
          {tr("Restore this experiment on the board to continue.", "请先在看板中恢复这个实验。")}
        </small>
      </section>
    );
  return (
    <section className={"experiment-page " + (result ? "has-report" : "")} data-step={step}>
      <div className="experiment-title line">
        <div>
          <small>
            {t.archived
              ? tr("Archived", "已废弃")
              : tr(step === 4 ? "Experiment results" : "Experiments")}
          </small>
          <h1>
            {step === 4
              ? trialTitle(t)
              : tr(
                  [
                    "New experiment",
                    "Clarify the idea",
                    "Review experiment",
                    "Running preview",
                    "Experiment results",
                    "Publish to paper",
                  ][step],
                )}
          </h1>
        </div>
        {t.signalSource && data.jobs.some((j) => j.id === t.signalSource?.id) && (
          <button
            className="subtle"
            title={t.signalSource.title + " · " + (t.signalSource.stamp ?? "")}
            onClick={() => go("job/" + t.signalSource!.id + "/" + (t.signalSource!.run ?? ""))}
          >
            {tr("Source signal", "来源信号")}
            {t.signalSource.version ? " v" + t.signalSource.version : ""}
          </button>
        )}
        {t.sessionId && data.sessions?.some((s) => s.id === t.sessionId) && (
          <button className="subtle" onClick={() => go("chat/" + t.sessionId)}>
            {tr("Source chat", "来源对话")}
          </button>
        )}
        {t.noteId && data.notes.some((n) => n.id === t.noteId) && (
          <button className="subtle" onClick={() => go("notebook/" + t.noteId)}>
            {tr("Source note", "来源笔记")}
          </button>
        )}
      </div>
      {result && (
        <div className="card primary-report">
          <TrialReport t={t} />
        </div>
      )}
      <div className="sheet-body card stack" key={step}>
        {step < 4 ? (
          <Steps labels={["Idea", "Clarify", "Review", "Run"]} index={step} />
        ) : (
          <span className="line">
            <span className="tag">{r ? tr("Synthetic · Demo") : tr("User observations")}</span>
            <small>{tr(t.date)}</small>
          </span>
        )}
        {step === 0 && (
          <>
            <label>
              {tr("What would you like to test?")}{" "}
              <textarea
                autoFocus
                rows={5}
                maxLength={1500}
                value={t.idea}
                onChange={(e) => patch({ idea: e.target.value, rule: undefined })}
                placeholder={
                  market === "stocks"
                    ? tr("Buy Google every time it drops 3%")
                    : tr("Buy ETH every time it drops 3%")
                }
              />
            </label>
            <button
              className="suggestion-row"
              onClick={() =>
                patch({
                  rule: undefined,
                  idea:
                    market === "stocks"
                      ? tr("Buy Google every time it drops 3%")
                      : tr("Buy ETH every time it drops 3%"),
                })
              }
            >
              <Sparkles size={16} />
              {tr("Try a 3% dip example")}
            </button>
            <button
              className="primary"
              disabled={!t.idea.trim()}
              onClick={() => {
                const next = propose(t.idea.trim(), market);
                if (t.idea !== parsedIdea || (!t.rule && next.rule)) {
                  set({
                    ...next,
                    noteId: t.noteId,
                    sessionId: t.sessionId,
                    signalSource: t.signalSource,
                    id: t.id,
                    parent: t.parent,
                    assumptions: t.assumptions,
                  });
                  remember(t.idea);
                }
                move(1);
              }}
            >
              {tr("Clarify idea")} <ArrowRight />
            </button>
          </>
        )}
        {step > 0 && step !== 5 && <div className="idea-quote">{t.idea}</div>}
        {t.replies?.map((reply, i) => (
          <div className="idea-quote" key={i}>
            {reply}
          </div>
        ))}
        {step === 1 && (
          <>
            <div className="agent-ask">
              <Mark size={24} />
              <div>
                <b>{tr("PingAI · Local guide")}</b>
                <p>
                  {r
                    ? tr(
                        "What should the " + r.pct + "% move be measured against?",
                        r.pct + "% 的涨跌幅应与哪个基准比较？",
                      )
                    : tr("What would count as a trigger, and how would you measure success?")}
                </p>
              </div>
            </div>
            {r ? (
              <>
                <div className="choice-grid">
                  {bases.map((b) => (
                    <button key={b} aria-pressed={t.basis === b} onClick={() => patch({ basis: b })}>
                      {tr(b)}
                    </button>
                  ))}
                </div>
                <div className="line">
                  <b>{tr("How far back?")}</b>
                  <small>{tr("Suggested · 3 years")}</small>
                </div>
                <div className="choice-grid windows">
                  {windows.map((w) => (
                    <button key={w} aria-pressed={t.window === w} onClick={() => patch({ window: w })}>
                      {tr(periodName(w))}
                    </button>
                  ))}
                </div>
                <small>
                  {tr(
                    "Infrequent moves can produce very few trades in a month. A longer sample helps check that. We also show the last 30 days.",
                  )}
                </small>
                <div className="refine">
                  <label>
                    {tr("Or clarify in your own words")}{" "}
                    <textarea
                      maxLength={400}
                      rows={2}
                      placeholder={tr("Compare with 5 sessions ago and test 1 year…")}
                      value={clarify}
                      onChange={(e) => {
                        update(e.target.value);
                        warn("");
                      }}
                    />
                  </label>
                  {clarify.trim() && (
                    <button
                      className="subtle"
                      onClick={() => {
                        const next = refine(t, clarify.trim());
                        if (next) {
                          set(next);
                          update("");
                          warn("Recognized settings updated. Check all assumptions before running.");
                        } else
                          warn(
                            "This preview could not apply that change. Edit the idea or adjust the settings below.",
                          );
                      }}
                    >
                      {tr("Apply clarification")} <ArrowRight />
                    </button>
                  )}
                  {warning && <small role="status">{tr(warning)}</small>}
                </div>
                <details className="evidence">
                  <summary>
                    {tr("Trading assumptions ·")} {r.symbol} · {money(r.amount)} {tr("per entry")}
                  </summary>
                  <div className="stack">
                    <div className="two-fields">
                      <label>
                        {tr("Instrument")}{" "}
                        <select
                          value={r.symbol}
                          onChange={(e) => {
                            const symbol = e.target.value as Asset;
                            patch({
                              stock: marketOf(symbol) === "stocks",
                              rule: { ...r, symbol, name: r.name.replace(r.symbol, symbol) },
                            });
                          }}
                        >
                          {symbols.map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      </label>
                      <label>
                        {tr("Move (%)")}{" "}
                        <input
                          type="number"
                          min=".01"
                          max="99"
                          step=".01"
                          value={r.pct || ""}
                          onChange={(e) => alter({ pct: Number(e.target.value) })}
                        />
                      </label>
                    </div>
                    <label>
                      {tr("Repeat entries")}{" "}
                      <select
                        value={t.crossing ? "cross" : "all"}
                        onChange={(e) => patch({ crossing: e.target.value === "cross" })}
                      >
                        <option value="all">{tr("Every qualifying close")}</option>
                        <option value="cross">{tr("First crossing only, then reset")}</option>
                      </select>
                    </label>
                    <div className="two-fields">
                      <label>
                        {tr("Buy amount (USD)")}{" "}
                        <input
                          type="number"
                          value={r.amount || ""}
                          onChange={(e) => alter({ amount: Number(e.target.value) })}
                        />
                      </label>
                      <label>
                        {tr("Starting cash (USD)")}{" "}
                        <input
                          type="number"
                          value={t.capital || ""}
                          onChange={(e) => patch({ capital: Number(e.target.value) })}
                        />
                      </label>
                    </div>
                    <label>
                      {tr("When should we exit?")}{" "}
                      <select value={t.hold} onChange={(e) => patch({ hold: Number(e.target.value) })}>
                        {[5, 20, 60, 0].map((n) => (
                          <option key={n} value={n}>
                            {n
                              ? tr("After " + n + " sessions", n + " 个交易日后")
                              : tr("Hold through the last day")}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      {tr("Research notes · excluded from calculation")}{" "}
                      <textarea
                        maxLength={2000}
                        rows={2}
                        value={t.assumptions}
                        onChange={(e) => patch({ assumptions: e.target.value })}
                      />
                    </label>
                  </div>
                </details>
                {(r.amount > t.capital || t.capital > 10000000) && (
                  <p className="hint">
                    {tr("Cash must cover a buy and stay below or equal to $10 million.")}
                  </p>
                )}
                <button
                  className="primary"
                  disabled={
                    !!clarify.trim() ||
                    !r.pct ||
                    r.pct < 0.01 ||
                    r.pct > 99 ||
                    r.amount < 1 ||
                    r.amount > t.capital ||
                    t.capital > 10000000
                  }
                  onClick={() => move(2)}
                >
                  {tr("Review assumptions")} <ArrowRight />
                </button>
              </>
            ) : (
              <>
                <label>
                  {tr("Define the event and outcome")}{" "}
                  <textarea
                    maxLength={2000}
                    rows={3}
                    value={t.assumptions}
                    onChange={(e) => patch({ assumptions: e.target.value })}
                    placeholder={tr(
                      "Define the event, what was knowable at the time and what to compare…",
                    )}
                  />
                </label>
                <label>
                  {tr("What evidence was available at the time?")}{" "}
                  <textarea
                    rows={2}
                    maxLength={1500}
                    placeholder={tr("Source, observation dates, gaps and holding period…")}
                    value={t.evidence ?? ""}
                    onChange={(e) => patch({ evidence: e.target.value })}
                  />
                </label>
                <p className="hint">
                  {tr(
                    "This idea needs historical evidence. Save the research plan, or review your own observations below. The local demo cannot fetch or verify events.",
                  )}
                </p>
                <label>
                  {tr("Optional · Observed return after each event (%)")}{" "}
                  <textarea
                    rows={2}
                    maxLength={2000}
                    placeholder={tr("One return per event, e.g. 2.1, -1.3, 0.5")}
                    value={t.outcome ?? ""}
                    onChange={(e) => patch({ outcome: e.target.value })}
                  />
                </label>
                {t.outcome?.trim() && !stats && (
                  <small>{tr("Use numbers separated by commas. Minimum return is −100%.")}</small>
                )}
                {stats && (
                  <>
                    <small>
                      {tr("Define the event and evidence above to review")} {stats.count}{" "}
                      {tr("observations.")}
                    </small>
                    <button
                      className="primary"
                      disabled={!t.assumptions.trim() || !t.evidence?.trim()}
                      onClick={() => move(2)}
                    >
                      {tr("Review observations")}
                    </button>
                  </>
                )}
                <button
                  className="primary"
                  onClick={() => {
                    store("Needs data");
                    go("experiments");
                  }}
                >
                  {tr("Save research plan")}
                </button>
              </>
            )}
            <button className="quiet" onClick={() => move(0)}>
              {tr("Edit original idea")}
            </button>
          </>
        )}
        {(step === 2 || step === 4) && !r && stats && (
          <>
            <h2>
              {tr("Event study ·")} {stats.count} {tr("observations")}
            </h2>
            <p>{t.assumptions}</p>
            <p>{t.evidence}</p>
            <details className="evidence">
              <summary>{tr("Provided returns (%)")}</summary>
              <p>{t.outcome}</p>
            </details>
            {step === 2 ? (
              <>
                <p className="hint">
                  {tr(
                    "Calculate average return and share of positive events from your inputs. No strategy will be published.",
                  )}
                </p>
                <div className="actions">
                  <button className="secondary" onClick={() => move(1)}>
                    {tr("Edit")}
                  </button>
                  <button
                    className="primary"
                    onClick={() => {
                      store("Completed");
                      move(4);
                    }}
                  >
                    {tr("Confirm & calculate")}
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="stats">
                  <div>
                    <small>{tr("Mean return")}</small>
                    <b>{stats.mean.toFixed(2)}%</b>
                  </div>
                  <div>
                    <small>{tr("Positive events")}</small>
                    <b>{stats.positive.toFixed(1)}%</b>
                  </div>
                </div>
                <p className="hint">
                  {tr(
                    "Research only. These are unverified observations, with no position sizing, time-series P&L or deployable entry rule.",
                  )}
                </p>
                <button className="secondary" onClick={revise}>
                  {tr("Revise")}
                </button>
              </>
            )}
          </>
        )}
        {step === 2 && r && (
          <>
            <h2>{r.name}</h2>
            <Plan t={t} />
            <p className="hint">
              {tr(
                "Local illustration only. Fractional buys, no costs or borrowing. Orders use the next simulated open. The test uses synthetic data and grants no trading permission.",
              )}
            </p>
            <div className="actions">
              <button className="secondary" onClick={() => move(1)}>
                <ArrowLeft />
                {tr("Edit")}
              </button>
              <button className="primary" onClick={() => move(3)}>
                <Play />
                {tr("Confirm & run")}
              </button>
            </div>
          </>
        )}
        {step < 3 && (
          <button
            className="quiet"
            disabled={!t.idea.trim()}
            onClick={() => {
              store("Draft");
              go("experiments");
            }}
          >
            {tr("Save draft")}
          </button>
        )}
        {step === 3 && (
          <>
            <div className="agent-ask" role="status">
              <Mark size={28} />
              <p>{tr("Replaying the sample and checking simulated fills…")}</p>
            </div>
            <progress className="stretch" />
            <button
              className="secondary"
              onClick={() => {
                store("Cancelled");
                go("experiments");
              }}
            >
              {tr("Cancel run")}
            </button>
          </>
        )}
        {step === 4 && r && (
          <>
            <h2>{tr("Review assumptions")}</h2>
            <Plan t={t} />
            {t.assumptions && <p>{t.assumptions}</p>}
            {parent?.rule && parent.state === "Completed" && (
              <div className="hint">
                {tr("Previous run ·")} {tr(describe(parent))} · {tr(periodName(parent.window))} ·{" "}
                {money((parent.result ?? simulate(parent)).net, true)}
              </div>
            )}
            <div className="actions">
              <button className="secondary" onClick={revise}>
                <GitBranch />
                {tr("Revise")}
              </button>
              {existing ? (
                <button className="primary" onClick={() => go("strategy/" + existing.id)}>
                  {existing.name} <ArrowRight />
                </button>
              ) : (
                <button
                  className="primary"
                  disabled={!canPublish}
                  onClick={() => {
                    let candidate = r.name;
                    for (let n = 2; data.strategies.some((s) => s.name === candidate); n++)
                      candidate = r.name + " " + n;
                    rename(candidate);
                    move(5);
                  }}
                >
                  {tr("Publish to paper")} <ArrowRight />
                </button>
              )}
            </div>
          </>
        )}
        {step === 5 && r && (
          <>
            <label>
              {tr("Strategy name")}{" "}
              <input value={name} maxLength={55} onChange={(e) => rename(e.target.value)} />
            </label>
            <Plan t={t} />
            <p className="hint">
              {tr("A new local paper card starts with")} {money(t.capital)}{" "}
              {tr(
                "and no positions. Backtest returns stay in Experiments. No feed or background trading is connected.",
              )}
            </p>
            <label className="checkline">
              <input type="checkbox" checked={approved} onChange={(e) => approve(e.target.checked)} />
              {tr("I reviewed this version and its simulated capital limit.")}
            </label>
            <div className="actions">
              <button className="secondary" onClick={() => move(4)}>
                {tr("Back")}
              </button>
              <button
                className="primary"
                disabled={!approved || !name.trim() || !canPublish}
                onClick={() =>
                  publish({
                    ...r,
                    name: name.trim(),
                    id: id(),
                    version: 1,
                    trialId: t.id,
                    capital: t.capital,
                    pnl: null,
                    active: true,
                    realized: 0,
                    costs: 0,
                    seed: 4,
                  })
                }
              >
                <Check />
                {tr("Confirm publication")}
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
