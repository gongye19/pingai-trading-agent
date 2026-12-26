import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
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
  symbolsFor,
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
  trialTitle,
  windows,
  type Trial,
  type Studio,
  type Paper,
} from "../lib/studio";
import { Mark, Coin } from "./art";
import { IdeaBox, Steps } from "./studio-ui";
import { Plot } from "./performance";
import { Sheet } from "./panels";

export function propose(idea: string, market: Market) {
  const t = newTrial(idea, market === "stocks");
  const parsed = interpret(idea);
  // Missing sizing is an explicit proposal that must still be reviewed.
  const candidate = parsed.rule ?? interpret(idea + " $100").rule;
  if (
    candidate &&
    marketOf(candidate.symbol) === market &&
    !/earnings|unless|negative|sentiment|announcement|if news|report|新闻|财报|情绪|热点/i.test(idea)
  )
    t.rule = candidate;
  if (/5 (days|sessions)|5天|五天/.test(idea)) t.basis = "5 sessions ago";
  if (/high|高点/i.test(idea)) t.basis = "20-session high";
  if (/6 months|半年/i.test(idea)) t.window = 180;
  if (/30 days|30天/i.test(idea)) t.window = 30;
  const parsedSettings = refine(t, idea);
  return parsedSettings ? { ...parsedSettings, replies: [] } : t;
}

function Outcome({ trial: t }: { trial: Trial }) {
  const run = t.result ?? simulate(t);
  return (
    <>
      <span className={run.net >= 0 ? "pos" : "neg"}>{money(run.net, true)}</span>
      <span>{run.fills.length} buys</span>
    </>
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
  const [search, find] = useState(""),
    [filter, set] = useState("All");
  const stock = market === "stocks";
  const list = data.trials.filter(
    (t) =>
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
      <section className="card lab-list">
        <div className="line section-title">
          <h2>Experiment history</h2>
          <label className="lab-search">
            <Search size={15} />
            <input
              aria-label="Search experiments"
              placeholder="Search experiments"
              value={search}
              onChange={(e) => find(e.target.value)}
            />
          </label>
        </div>
        <div className="filter-row">
          {["All", "Completed", "Draft", "Published"].map((f) => (
            <button key={f} aria-pressed={filter === f} onClick={() => set(f)}>
              {f}
            </button>
          ))}
        </div>
        <div className="lab-row col-label">
          <span>Experiment</span>
          <span>Status</span>
          <span>Period</span>
          <span>Net P&L</span>
          <span>Entries</span>
          <span />
        </div>
        {list.map((t) => {
          const published = data.strategies.some((s) => s.trialId === t.id);
          return (
            <button key={t.id} className="lab-row" onClick={() => open(t)}>
              <span className="entity">
                {t.rule ? (
                  <Coin asset={t.rule.symbol} />
                ) : (
                  <span className="task-icon">
                    <FlaskConical size={17} />
                  </span>
                )}
                <span>
                  <b>{trialTitle(t)}</b>
                  <small>
                    {t.parent ? "Revision · " : ""}
                    {t.date} · {t.rule ? t.basis : "Research idea"}
                  </small>
                </span>
              </span>
              <span>
                <span
                  className={
                    "status " + (published ? "published" : t.state === "Completed" ? "running" : "")
                  }
                >
                  <i />
                  {published ? "Published" : t.state}
                </span>
              </span>
              <span>{t.rule ? periodName(t.window) : "—"}</span>
              {t.state === "Completed" && t.rule ? (
                <Outcome trial={t} />
              ) : (
                <>
                  <span>—</span>
                  <span>
                    {t.state === "Completed" && t.outcome
                      ? outcomeStats(t.outcome)?.count + " events"
                      : "—"}
                  </span>
                </>
              )}
              <ChevronRight className="chev" />
            </button>
          );
        })}
        {!list.length && <p className="empty">No experiments match these filters.</p>}
      </section>
      <small className="demo-foot">
        <FlaskConical size={14} />
        Local experiments use synthetic prices. Each new run keeps its own assumptions and results.
      </small>
    </div>
  );
}

function Plan({ t }: { t: Trial }) {
  return (
    <div className="summary">
      <div>
        <span>Trigger</span>
        <strong>{describe(t)}</strong>
      </div>
      <div>
        <span>History</span>
        {periodName(t.window)} · Synthetic
      </div>
      <div>
        <span>Buy</span>
        {money(t.rule!.amount)} at next open
      </div>
      <div>
        <span>Starting cash</span>
        {money(t.capital)}
      </div>
      <div>
        <span>Exit</span>
        {t.hold ? "After " + t.hold + " sessions" : "Hold to end"}
      </div>
    </div>
  );
}
export function TrialReport({ t }: { t: Trial }) {
  const [short, set] = useState(false);
  const window = short ? 30 : t.window;
  const run = (short ? t.recent : t.result) ?? simulate(t, window);
  return (
    <div className="trial-report">
      <div className="line">
        <b>Backtest P&L</b>
        {t.window !== 30 && (
          <div className="seg">
            {[false, true].map((s) => (
              <button type="button" key={String(s)} aria-pressed={short === s} onClick={() => set(s)}>
                {s ? "30 days" : periodName(t.window)}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="results">
        <b className={run.net < 0 ? "neg" : "pos"}>{money(run.net, true)}</b>
        <span>{((run.net / t.capital) * 100).toFixed(2)}% return</span>
      </div>
      <Plot key={window} points={run.points} period="30D" asOf={0} compact sampleDays={window} />
      <div className="stats">
        <div>
          <small>Buys</small>
          <b>{run.fills.length}</b>
        </div>
        <div>
          <small>Max drawdown</small>
          <b>{run.drawdown.toFixed(2)}%</b>
        </div>
        <div>
          <small>Open lots</small>
          <b>{run.open}</b>
        </div>
      </div>
      {run.fills.length === 0 && (
        <p className="hint">No fills in this window. Check the trigger and available cash.</p>
      )}
      <details className="evidence">
        <summary>Simulated trade log · {run.fills.length} entries</summary>
        <div className="ledger">
          {run.fills.map((f) => (
            <div key={f.day} className="line">
              <span>Day {f.day}</span>
              <span>
                Buy {money(f.amount)} at {money(f.price)}
              </span>
            </div>
          ))}
          <p>
            {run.exits} exits · {run.skipped} skipped for cash
            {run.pending ? " · Last entry pending" : ""}
          </p>
        </div>
      </details>
      <small>
        Synthetic daily prices · No fees, slippage or exchange calendar. Open positions marked at the
        final close.
      </small>
    </div>
  );
}

export function ExperimentSheet({
  initial,
  market,
  data,
  close,
  record,
  publish,
  go,
}: {
  initial: Trial;
  market: Market;
  data: Studio;
  close: () => void;
  record: (t: Trial) => void;
  publish: (s: Paper) => void;
  go: (s: string) => void;
}) {
  const [t, set] = useState<Trial>(() =>
    initial.state === "Cancelled" ? { ...initial, parent: initial.id, id: "", state: "Draft" } : initial,
  );
  const [step, move] = useState(t.state === "Completed" ? 4 : t.idea ? 1 : 0);
  const [name, rename] = useState("");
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
    const next = {
      ...t,
      ...(step === 0 && !t.rule ? { rule: propose(t.idea, market).rule } : {}),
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
    set({ ...t, id: "", result: undefined, recent: undefined, parent: t.id, state: "Draft" });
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
  return (
    <Sheet
      title={
        [
          "New experiment",
          "Clarify the idea",
          "Review experiment",
          "Running preview",
          "Experiment results",
          "Publish to paper",
        ][step]
      }
      close={
        step === 3
          ? () => {
              store("Cancelled");
              close();
            }
          : close
      }
      key={step}
    >
      <div className="sheet-body stack">
        {step < 4 ? (
          <Steps labels={["Idea", "Clarify", "Review", "Run"]} index={step} />
        ) : (
          <span className="line">
            <span className="tag">{r ? "Synthetic · Demo" : "User observations"}</span>
            <small>{t.date}</small>
          </span>
        )}
        {step === 0 && (
          <>
            <label>
              What would you like to test?
              <textarea
                autoFocus
                rows={5}
                maxLength={1500}
                value={t.idea}
                onChange={(e) => patch({ idea: e.target.value, rule: undefined })}
                placeholder={
                  market === "stocks"
                    ? "Buy Google every time it drops 3%"
                    : "Buy ETH every time it drops 3%"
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
                      ? "Buy Google every time it drops 3%"
                      : "Buy ETH every time it drops 3%",
                })
              }
            >
              <Sparkles size={16} />
              Try a 3% dip example
            </button>
            <button
              className="primary"
              disabled={!t.idea.trim()}
              onClick={() => {
                const next = propose(t.idea.trim(), market);
                if (t.idea !== parsedIdea || (!t.rule && next.rule)) {
                  set({ ...next, id: t.id, parent: t.parent, assumptions: t.assumptions });
                  remember(t.idea);
                }
                move(1);
              }}
            >
              Clarify idea <ArrowRight />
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
                <b>PingAI · Local guide</b>
                <p>
                  {r
                    ? "What should the " + r.pct + "% move be measured against?"
                    : "What would count as a trigger, and how would you measure success?"}
                </p>
              </div>
            </div>
            {r ? (
              <>
                <div className="choice-grid">
                  {bases.map((b) => (
                    <button key={b} aria-pressed={t.basis === b} onClick={() => patch({ basis: b })}>
                      {b}
                    </button>
                  ))}
                </div>
                <div className="line">
                  <b>How far back?</b>
                  <small>Suggested · 3 years</small>
                </div>
                <div className="choice-grid windows">
                  {windows.map((w) => (
                    <button key={w} aria-pressed={t.window === w} onClick={() => patch({ window: w })}>
                      {periodName(w)}
                    </button>
                  ))}
                </div>
                <small>
                  Infrequent moves can produce very few trades in a month. A longer sample helps check
                  that. We also show the last 30 days.
                </small>
                <div className="refine">
                  <label>
                    Or clarify in your own words
                    <textarea
                      maxLength={400}
                      rows={2}
                      placeholder="Compare with 5 sessions ago and test 1 year…"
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
                      Apply clarification <ArrowRight />
                    </button>
                  )}
                  {warning && <small role="status">{warning}</small>}
                </div>
                <details className="evidence">
                  <summary>
                    Trading assumptions · {r.symbol} · {money(r.amount)} per entry
                  </summary>
                  <div className="stack">
                    <div className="two-fields">
                      <label>
                        Instrument
                        <select
                          value={r.symbol}
                          onChange={(e) => {
                            const symbol = e.target.value as Asset;
                            alter({ symbol, name: r.name.replace(r.symbol, symbol) });
                          }}
                        >
                          {symbolsFor(market).map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Move (%)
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
                      Repeat entries
                      <select
                        value={t.crossing ? "cross" : "all"}
                        onChange={(e) => patch({ crossing: e.target.value === "cross" })}
                      >
                        <option value="all">Every qualifying close</option>
                        <option value="cross">First crossing only, then reset</option>
                      </select>
                    </label>
                    <div className="two-fields">
                      <label>
                        Buy amount (USD)
                        <input
                          type="number"
                          value={r.amount || ""}
                          onChange={(e) => alter({ amount: Number(e.target.value) })}
                        />
                      </label>
                      <label>
                        Starting cash (USD)
                        <input
                          type="number"
                          value={t.capital || ""}
                          onChange={(e) => patch({ capital: Number(e.target.value) })}
                        />
                      </label>
                    </div>
                    <label>
                      When should we exit?
                      <select value={t.hold} onChange={(e) => patch({ hold: Number(e.target.value) })}>
                        {[5, 20, 60, 0].map((n) => (
                          <option key={n} value={n}>
                            {n ? "After " + n + " sessions" : "Hold through the last day"}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Research notes · excluded from calculation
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
                  <p className="hint">Cash must cover a buy and stay below or equal to $10 million.</p>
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
                  Review assumptions <ArrowRight />
                </button>
              </>
            ) : (
              <>
                <label>
                  Define the event and outcome
                  <textarea
                    maxLength={2000}
                    rows={3}
                    value={t.assumptions}
                    onChange={(e) => patch({ assumptions: e.target.value })}
                    placeholder="Define the event, what was knowable at the time and what to compare…"
                  />
                </label>
                <label>
                  What evidence was available at the time?
                  <textarea
                    rows={2}
                    maxLength={1500}
                    placeholder="Source, observation dates, gaps and holding period…"
                    value={t.evidence ?? ""}
                    onChange={(e) => patch({ evidence: e.target.value })}
                  />
                </label>
                <p className="hint">
                  This idea needs historical evidence. Save the research plan, or review your own
                  observations below. The local demo cannot fetch or verify events.
                </p>
                <label>
                  Optional · Observed return after each event (%)
                  <textarea
                    rows={2}
                    maxLength={2000}
                    placeholder="One return per event, e.g. 2.1, -1.3, 0.5"
                    value={t.outcome ?? ""}
                    onChange={(e) => patch({ outcome: e.target.value })}
                  />
                </label>
                {t.outcome?.trim() && !stats && (
                  <small>Use numbers separated by commas. Minimum return is −100%.</small>
                )}
                {stats && (
                  <>
                    <small>
                      Define the event and evidence above to review {stats.count} observations.
                    </small>
                    <button
                      className="primary"
                      disabled={!t.assumptions.trim() || !t.evidence?.trim()}
                      onClick={() => move(2)}
                    >
                      Review observations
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
                  Save research plan
                </button>
              </>
            )}
            <button className="quiet" onClick={() => move(0)}>
              Edit original idea
            </button>
          </>
        )}
        {(step === 2 || step === 4) && !r && stats && (
          <>
            <h2>Event study · {stats.count} observations</h2>
            <p>{t.assumptions}</p>
            <p>{t.evidence}</p>
            <details className="evidence">
              <summary>Provided returns (%)</summary>
              <p>{t.outcome}</p>
            </details>
            {step === 2 ? (
              <>
                <p className="hint">
                  Calculate average return and share of positive events from your inputs. No strategy
                  will be published.
                </p>
                <div className="actions">
                  <button className="secondary" onClick={() => move(1)}>
                    Edit
                  </button>
                  <button
                    className="primary"
                    onClick={() => {
                      store("Completed");
                      move(4);
                    }}
                  >
                    Confirm & calculate
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="stats">
                  <div>
                    <small>Mean return</small>
                    <b>{stats.mean.toFixed(2)}%</b>
                  </div>
                  <div>
                    <small>Positive events</small>
                    <b>{stats.positive.toFixed(1)}%</b>
                  </div>
                </div>
                <p className="hint">
                  Research only. These are unverified observations, with no position sizing, time-series
                  P&L or deployable entry rule.
                </p>
                <button className="secondary" onClick={revise}>
                  Revise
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
              Local illustration only. Fractional buys, no costs or borrowing. Orders use the next
              simulated open. The test uses synthetic data and grants no trading permission.
            </p>
            <div className="actions">
              <button className="secondary" onClick={() => move(1)}>
                <ArrowLeft />
                Edit
              </button>
              <button className="primary" onClick={() => move(3)}>
                <Play />
                Confirm & run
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
            Save draft
          </button>
        )}
        {step === 3 && (
          <>
            <div className="agent-ask" role="status">
              <Mark size={28} />
              <p>Replaying the sample and checking simulated fills…</p>
            </div>
            <progress className="stretch" />
            <button
              className="secondary"
              onClick={() => {
                store("Cancelled");
                go("experiments");
              }}
            >
              Cancel run
            </button>
          </>
        )}
        {step === 4 && r && (
          <>
            <h2>{r.name}</h2>
            <TrialReport t={t} />
            {parent?.rule && parent.state === "Completed" && (
              <div className="hint">
                Previous run · {describe(parent)} · {periodName(parent.window)} ·{" "}
                {money((parent.result ?? simulate(parent)).net, true)}
              </div>
            )}
            <details className="evidence">
              <summary>Review assumptions</summary>
              <Plan t={t} />
              {t.assumptions && <p>{t.assumptions}</p>}
            </details>
            <div className="actions">
              <button className="secondary" onClick={revise}>
                <GitBranch />
                Revise
              </button>
              {existing ? (
                <button className="primary" onClick={() => go("strategy/" + existing.id)}>
                  View paper strategy
                </button>
              ) : (
                <button
                  className="primary"
                  disabled={!(t.result ?? simulate(t)).fills.length}
                  onClick={() => {
                    let candidate = r.name;
                    for (let n = 2; data.strategies.some((s) => s.name === candidate); n++)
                      candidate = r.name + " " + n;
                    rename(candidate);
                    move(5);
                  }}
                >
                  Publish to paper <ArrowRight />
                </button>
              )}
            </div>
          </>
        )}
        {step === 5 && r && (
          <>
            <label>
              Strategy name
              <input value={name} maxLength={55} onChange={(e) => rename(e.target.value)} />
            </label>
            <Plan t={t} />
            <p className="hint">
              A new local paper card starts with {money(t.capital)} and no positions. Backtest returns
              stay in Experiments. No feed or background trading is connected.
            </p>
            <label className="checkline">
              <input type="checkbox" checked={approved} onChange={(e) => approve(e.target.checked)} />I
              reviewed this version and its simulated capital limit.
            </label>
            <div className="actions">
              <button className="secondary" onClick={() => move(4)}>
                Back
              </button>
              <button
                className="primary"
                disabled={!approved || !name.trim() || !!existing}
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
                Confirm publication
              </button>
            </div>
          </>
        )}
      </div>
    </Sheet>
  );
}
