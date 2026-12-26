"use client";

import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  CirclePause,
  Menu,
  PanelLeft,
  Pencil,
  Play,
  Plus,
  RotateCw,
  Trash2,
} from "lucide-react";
import {
  assets,
  cryptoExample,
  instrument,
  markets,
  parseRoute,
  marketUrl,
  type Market,
  id,
  label,
  makeRule,
  money,
  now,
  symbolsFor,
  type Asset,
  type Item,
  type Note,
  type Rule,
} from "../lib/demo";
import { Coin, Mark } from "./art";
import { stockExample } from "../lib/stocks";
import { SideNav, nav, MarketSwitch } from "./navigation";
import { Performance, Replay } from "./performance";
import { Heading, Brief, Events, Strategies, Status } from "./overview";
import { Assistant } from "./assistant";
import { StrategyBoard } from "./board";
import { ExperimentSheet, Experiments, TrialReport, propose } from "./experiments";
import { Signals, JobEditor, jobFrom } from "./research";
import {
  prepare,
  describe,
  newTrial,
  trialTitle,
  type Trial,
  type Job,
  type Studio,
} from "../lib/studio";
import { Confirm, EventDetail, Finder, Sheet, SignalEditor } from "./panels";

type Api = "ready" | "offline" | "unexpected";
const formatDate = (date: number) =>
  new Date(date).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    timeZone: "Asia/Hong_Kong",
  });

export function Workspace({ api }: { api: Api }) {
  const [handoff, transfer] = useState<{ market: Market; text: string }>();
  const [locationState, setLocationState] = useState(() => parseRoute(""));
  useEffect(() => {
    function sync() {
      const next = parseRoute(location.hash);
      setLocationState(next);
      transfer((prev) => (prev?.market === next.market && next.route === "ai" ? prev : undefined));
    }
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  function moveIdea(market: Market, text: string) {
    transfer({ market, text });
    location.hash = marketUrl(market, "ai");
  }
  return (
    <MarketWorkspace
      key={locationState.market}
      initialQuery={handoff?.market === locationState.market ? handoff.text : ""}
      moveIdea={moveIdea}
      api={api}
      {...locationState}
    />
  );
}

function MarketWorkspace({
  api,
  market,
  route,
  initialQuery,
  moveIdea,
}: {
  api: Api;
  market: Market;
  route: string;
  initialQuery: string;
  moveIdea: (market: Market, text: string) => void;
}) {
  const config = markets[market];
  const key = config.storage;
  const [example] = useState(() => prepare(market === "stocks" ? stockExample : cryptoExample, market));
  const [data, write] = useState<Studio>(example);
  const [loaded, load] = useState(false);
  const [asOf, setTime] = useState(Date.UTC(2026, 11, 25));

  const [modal, open] = useState("");
  const [collapsed, collapse] = useState(false);
  const [mobile, menu] = useState(false);
  const [trial, setTrial] = useState<Trial>(() => newTrial("", market === "stocks"));
  const [job, setJob] = useState<Job>();
  const [chosenJob, focusJob] = useState("");
  const [asset, select] = useState<Asset>(config.initial);
  const [draft, setDraft] = useState<Rule>(makeRule(config.initial));
  const [event, setEvent] = useState<Item>();
  const [query, setQuery] = useState(initialQuery);
  const [queryStrategy, setQueryStrategy] = useState<string>();
  const [note, setNote] = useState<Note>();
  const [notice, notify] = useState("");
  const [storageError, storageFail] = useState(false);

  useEffect(() => {
    try {
      const s = localStorage.getItem(key);
      if (s) write({ ...example, ...JSON.parse(s) });
    } catch {
      storageFail(true);
    }
    load(true);
    setTime(Date.now());
    const wide = window.matchMedia("(min-width:1051px)");
    const clearMenu = () => menu(false);
    wide.addEventListener("change", clearMenu);
    const keys = (e: KeyboardEvent) => {
      if (e.key === "Escape") menu(false);
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "k" &&
        !document.querySelector("dialog[open]")
      ) {
        e.preventDefault();
        open("search");
      }
    };

    window.addEventListener("keydown", keys);
    return () => {
      wide.removeEventListener("change", clearMenu);

      window.removeEventListener("keydown", keys);
    };
  }, [key]);
  useEffect(() => {
    open("");
    menu(false);
    window.scrollTo(0, 0);
  }, [route]);
  useEffect(() => {
    if (loaded && !storageError)
      try {
        localStorage.setItem(key, JSON.stringify(data));
      } catch {
        storageFail(true);
      }
  }, [data, loaded, storageError, key]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(t);
  }, [notice]);
  const current = data.strategies.find((s) => "strategy/" + s.id === route);
  const source = data.trials.find((t) => t.id === current?.trialId);
  const currentPage = nav.find(([k]) => k === route);
  const view = current ? "detail" : (currentPage?.[0] ?? "overview");
  const close = () => open("");
  function go(to: string) {
    close();
    menu(false);

    const next = marketUrl(market, to);
    if (location.hash !== next) location.hash = next;
    else window.scrollTo(0, 0);
  }
  function ask(text: string, strategyId?: string) {
    setQueryStrategy(strategyId);
    setQuery(text);
    go("ai");
  }
  function details(e: Item) {
    setEvent(e);
    open("event");
  }
  function experiment(t: Trial) {
    setTrial(t);
    open("experiment");
  }
  function explore(q = "") {
    experiment(propose(q, market));
  }
  function startJob(j: Job) {
    setJob(j);
    open("job");
  }
  function newSignal(symbol: Asset = config.initial, rule = makeRule(symbol)) {
    setDraft(rule);
    open("signal");
  }
  function save(
    values: Partial<Studio>,
    kind: Item["kind"],
    title: string,
    detail: string,
    strategy?: string,
  ) {
    const updated = {
      ...data,
      ...values,
      read: false,
      events: [{ id: id(), title, kind, detail, strategy, time: now() }, ...data.events],
    };
    write(updated);
    notify(title);
    close();
  }
  function saveNote(text: string, prev?: Note) {
    const next = { id: prev?.id ?? id(), text, date: now() };
    save(
      { notes: [next, ...data.notes.filter((n) => n.id !== prev?.id)] },
      "note",
      prev ? "Note updated" : "Note saved",
      "Saved in this browser’s notebook. No trading rules changed.",
    );
  }
  function showItem(a: Asset) {
    select(a);
    open("asset");
  }
  const events = (list: Item[]) => <Events data={data} events={list} select={details} />;
  const add = (
    <button className="primary create" onClick={() => explore()}>
      <Plus /> New experiment
    </button>
  );
  const assetData = assets[asset];
  const totals = data.strategies.reduce((t, s) => t + (s.pnl ?? 0), 0);
  return (
    <div className={"shell " + (collapsed ? "collapsed" : "")}>
      <SideNav
        data={data}
        route={route}
        go={go}
        open={open}
        asset={showItem}
        mobile={mobile}
        hide={() => menu(false)}
      />
      <main inert={mobile}>
        <header className="topbar">
          <div className="title-group">
            <button
              className="icon-btn desktop"
              onClick={() => collapse(!collapsed)}
              aria-label="Toggle sidebar"
            >
              <PanelLeft />
            </button>
            <button className="icon-btn mobile" onClick={() => menu(true)} aria-label="Open menu">
              <Menu />
            </button>
            <span className="divider" />
            {current ? (
              <button className="subtle" onClick={() => go("strategies")}>
                <ArrowLeft /> Strategies
              </button>
            ) : (
              <h1>{currentPage?.[1] ?? "Overview"}</h1>
            )}
          </div>
          <MarketSwitch market={market} route={route} />
          <div className="top-actions">
            <button className="mode" data-state={api} onClick={() => open("settings")}>
              <i /> Demo mode <ChevronDown size={13} />
            </button>
            <button
              className="icon-btn bell"
              aria-label="Notifications"
              onClick={() => {
                open("notifications");
                write({ ...data, read: true });
              }}
            >
              <Bell />
              {!data.read && <i />}
            </button>
            {view === "signals" ? (
              <button className="primary create" onClick={() => startJob(jobFrom(""))}>
                <Plus /> New signal
              </button>
            ) : view === "notebook" ? (
              <button
                className="primary create"
                onClick={() => {
                  setNote(undefined);
                  open("note");
                }}
              >
                <Plus /> New note
              </button>
            ) : (
              add
            )}
          </div>
        </header>
        <div className="content">
          {storageError && (
            <div className="hint">
              Local storage unavailable. Changes will not persist after refresh.
            </div>
          )}
          {view === "overview" && (
            <div className="dashboard">
              <Performance strategies={data.strategies} seed={market === "stocks" ? 5 : 0} asOf={asOf} />
              <Brief market={market} data={data} ask={ask} open={() => open("brief")} />
              <section className="card">
                <Heading title="Strategies" action={() => go("strategies")} />
                <Strategies strategies={data.strategies.slice(0, 4)} go={go} />
              </section>
              <section className="card">
                <Heading title="Recent activity" action={() => go("activity")} />
                {events(data.events.slice(0, 4))}
              </section>
            </div>
          )}
          {view === "strategies" && <StrategyBoard data={data} market={market} go={go} commit={save} />}
          {view === "experiments" && <Experiments data={data} market={market} open={experiment} />}
          {current && (
            <>
              <div className="line detail-title">
                <div className="entity">
                  <Coin asset={current.symbol} size={42} />
                  <span>
                    <h1>{current.name}</h1>
                    <small>
                      {instrument(current.symbol)} · v{current.version} · Simulation
                    </small>
                  </span>
                  <Status active={current.active} />
                </div>
                <div className="actions">
                  <button
                    className="secondary"
                    onClick={() => {
                      if (source) experiment({ ...source, id: "", state: "Draft", parent: source.id });
                      else
                        experiment({
                          ...newTrial(
                            "Buy " +
                              current.symbol +
                              " when it " +
                              current.direction +
                              " " +
                              current.pct +
                              "% from the session open.",
                            market === "stocks",
                          ),
                          basis: "Session open",
                          rule: current,
                          window: 30,
                          hold: 0,
                        });
                    }}
                  >
                    <Pencil /> Revise in lab
                  </button>
                  <button className="secondary" onClick={() => open("confirm")}>
                    {current.active ? <CirclePause /> : <Play />}
                    {current.active ? "Pause" : "Resume"}
                  </button>
                </div>
              </div>
              <div className="dashboard detail">
                <Performance key={current.id} strategies={[current]} asOf={asOf} seed={current.seed} />
                <section className="card padded stack">
                  <h2>Entry rule</h2>
                  <p className="rule">
                    {source ? describe(source) : label(current) + " from the day open"} · Buy{" "}
                    <b>{money(current.amount)}</b>.
                  </p>
                  <div className="summary">
                    <div>
                      <span>Evaluate</span>
                      {source ? "Session close" : "Hourly close"}
                    </div>
                    <div>
                      <span>Entry limit</span>Once per day
                    </div>
                    <div>
                      <span>Rule time zone</span>
                      {config.zone}
                    </div>
                    <div>
                      <span>Duration</span>
                      {source ? "Paper preview" : current.today ? "Today" : "30 days"}
                    </div>
                  </div>
                  <button
                    className="secondary"
                    onClick={() => ask("Why did " + current.name + " behave this way?", current.id)}
                  >
                    <Mark size={18} /> Ask PingAI
                  </button>
                </section>
                <section className="card padded">
                  {source ? (
                    <>
                      <button className="subtle source-btn" onClick={() => experiment(source)}>
                        View source experiment <ArrowRight />
                      </button>
                      <TrialReport t={source} />
                    </>
                  ) : (
                    <Replay rule={current} asOf={asOf} />
                  )}
                </section>
                <section className="card">
                  <Heading title="Strategy activity" />
                  {events(data.events.filter((e) => e.strategy === current.id))}
                </section>
              </div>
            </>
          )}
          {view === "ai" && (
            <Assistant
              moveIdea={moveIdea}
              market={market}
              key={query}
              data={data}
              query={query}
              strategyId={queryStrategy}
              ask={ask}
              note={saveNote}
              explore={explore}
              signal={(q) => startJob(jobFrom(q))}
            />
          )}
          {view === "signals" && (
            <Signals
              key={chosenJob + "-" + data.jobs.find((j) => j.id === chosenJob)?.version}
              focus={chosenJob}
              market={market}
              data={data}
              start={startJob}
              commit={save}
              experiment={explore}
              price={() => newSignal()}
            />
          )}
          {view === "activity" && (
            <div className="card">
              <Heading title="Workspace history" />
              {events(data.events)}
            </div>
          )}
          {view === "notebook" && (
            <div className="notes">
              {data.notes.map((n) => (
                <section className="card padded stack" key={n.id}>
                  <div className="line">
                    <small>{n.date}</small>
                    <button
                      className="icon-btn"
                      aria-label="Edit note"
                      onClick={() => {
                        setNote(n);
                        open("note");
                      }}
                    >
                      <Pencil />
                    </button>
                  </div>
                  <p>{n.text}</p>
                  <button className="subtle" onClick={() => explore(n.text)}>
                    Start experiment <ArrowRight />
                  </button>
                  <button className="subtle" onClick={() => ask(n.text)}>
                    Explore with PingAI <ArrowRight />
                  </button>
                </section>
              ))}
              {!data.notes.length && <p>Save your first idea with New note.</p>}
            </div>
          )}
        </div>
      </main>
      {modal === "search" && (
        <Finder
          data={data}
          close={close}
          go={(url) => {
            const [type, ref] = url.split("/");
            if (type === "experiment") {
              const target = data.trials.find((x) => x.id === ref);
              if (target) {
                experiment(target);
                return;
              }
            }
            if (type === "job") {
              focusJob(ref);
              go("signals");
              return;
            }
            go(url);
          }}
        />
      )}
      {modal === "job" && job && (
        <JobEditor
          initial={job}
          stock={market === "stocks"}
          close={close}
          save={(j) => {
            focusJob(j.id);
            save(
              { jobs: [j, ...data.jobs.filter((x) => x.id !== j.id)] },
              "signal",
              "Signal saved",
              j.title + " · Local schedule only.",
            );
            go("signals");
          }}
        />
      )}
      {modal === "experiment" && (
        <ExperimentSheet
          initial={trial}
          market={market}
          data={data}
          go={go}
          close={close}
          record={(t) => {
            write((prev) => ({
              ...prev,
              trials: [t, ...prev.trials.filter((x) => x.id !== t.id)],
              read: false,
              events: [
                {
                  id: id(),
                  title: "Experiment · " + t.state,
                  kind: "update",
                  time: now(),
                  detail: trialTitle(t) + " · " + t.idea,
                },
                ...prev.events,
              ],
            }));
            if (t.state !== "Completed") notify("Experiment · " + t.state);
          }}
          publish={(s) => {
            save(
              { strategies: [s, ...data.strategies] },
              "update",
              "Paper strategy published",
              s.name + " · No positions transferred.",
              s.id,
            );
            go("strategies");
          }}
        />
      )}
      {modal === "confirm" && current && (
        <Confirm
          strategy={current}
          close={close}
          apply={() =>
            save(
              {
                strategies: data.strategies.map((s) =>
                  s.id === current.id ? { ...s, active: !s.active } : s,
                ),
              },
              "pause",
              current.active ? "Strategy paused" : "Simulation resumed",
              current.active
                ? "New simulated entries are paused. History is unchanged."
                : "New simulated entries enabled for " + current.name + ".",
              current.id,
            )
          }
        />
      )}
      {modal === "signal" && (
        <SignalEditor
          initial={draft}
          close={close}
          save={(rule) => {
            const { symbol, direction, pct } = rule;
            save(
              { signals: [{ id: id(), symbol, direction, pct, active: true }, ...data.signals] },
              "signal",
              "Signal created",
              label(rule) + " from day open. No strategy was changed.",
            );
            go("signals");
          }}
        />
      )}
      {modal === "event" && event && (
        <EventDetail
          event={event}
          strategy={data.strategies.find((s) => s.id === event.strategy)}
          go={go}
          close={close}
        />
      )}
      {modal === "notifications" && (
        <Sheet title="Notifications" close={close}>
          {events(data.events.slice(0, 6))}
          <button className="secondary inset" onClick={() => go("activity")}>
            All activity <ChevronRight />
          </button>
        </Sheet>
      )}
      {modal === "brief" && (
        <Sheet title="Daily brief" close={close}>
          <div className="sheet-body stack">
            <small>{formatDate(asOf)} · Demo snapshot</small>
            <h2>{money(totals, true)} total net P&L</h2>
            <p>
              {data.strategies.reduce((a, b) => ((a.pnl ?? 0) > (b.pnl ?? 0) ? a : b)).name} is your top
              contributor. {config.highlight}’s latest signal did not create another entry because its
              daily limit was already reached.
            </p>
            <div className="summary">
              {data.strategies.map((s) => (
                <div key={s.id}>
                  <span>{s.name}</span>
                  <b>{s.pnl === null ? "No fills" : money(s.pnl, true)}</b>
                </div>
              ))}
            </div>
            <button
              className="primary"
              onClick={() => ask("Why didn’t " + config.highlight + " buy again?")}
            >
              Explore the {config.highlight} signal <ArrowRight />
            </button>
          </div>
        </Sheet>
      )}
      {modal === "asset" && (
        <Sheet title={assetData.name} close={close}>
          <div className="sheet-body stack">
            <div className="entity">
              <Coin asset={asset} size={46} />
              <h1>{money(assetData.price)}</h1>
              <b className={assetData.move < 0 ? "neg" : "pos"}>{assetData.move}%</b>
            </div>
            <small>{asset} · Sample price and change since day open</small>
            <button className="secondary" onClick={() => newSignal(asset)}>
              Track a signal <ArrowRight />
            </button>
            <button className="primary" onClick={() => explore("Buy " + asset + " when it drops 3%")}>
              Test a {asset} idea <Plus />
            </button>
          </div>
        </Sheet>
      )}
      {modal === "watch" && (
        <Sheet title="Edit watchlist" close={close} center>
          <div className="sheet-body stack">
            <p>Select assets to show in the sidebar.</p>
            {symbolsFor(market).map((s) => (
              <button
                className="line pick"
                key={s}
                aria-pressed={data.watch.includes(s)}
                onClick={() =>
                  write({
                    ...data,
                    watch: data.watch.includes(s)
                      ? data.watch.filter((a) => a !== s)
                      : [...data.watch, s],
                  })
                }
              >
                <span className="entity">
                  <Coin asset={s} size={27} />
                  {assets[s].name}
                </span>
                {data.watch.includes(s) && <Check />}
              </button>
            ))}
            <button className="primary" onClick={close}>
              Done
            </button>
          </div>
        </Sheet>
      )}
      {modal === "note" && (
        <Sheet title={note ? "Edit note" : "New note"} close={close} center>
          <form
            className="sheet-body stack"
            onSubmit={(e) => {
              e.preventDefault();
              const text = String(new FormData(e.currentTarget).get("body")).trim();
              if (text) saveNote(text, note);
            }}
          >
            <textarea
              name="body"
              aria-label="Note text"
              rows={6}
              required
              maxLength={1500}
              defaultValue={note?.text}
              placeholder="Capture a thought or an assumption…"
            />
            <div className="actions">
              {note && (
                <button className="secondary" type="button" onClick={() => open("delete")}>
                  <Trash2 />
                  Delete
                </button>
              )}
              <button className="primary">Save note</button>
            </div>
          </form>
        </Sheet>
      )}
      {modal === "delete" && note && (
        <Sheet title="Delete this note?" close={close} center>
          <div className="sheet-body actions">
            <button className="secondary" onClick={close}>
              Cancel
            </button>
            <button
              className="primary"
              onClick={() =>
                save(
                  { notes: data.notes.filter((n) => n.id !== note.id) },
                  "note",
                  "Note deleted",
                  "Removed a local notebook entry.",
                )
              }
            >
              Delete note
            </button>
          </div>
        </Sheet>
      )}
      {modal === "settings" && (
        <Sheet title="Workspace settings" close={close}>
          <div className="sheet-body stack">
            <h2>Demo mode</h2>
            <p>
              This is a local interface preview. Prices, performance, positions and activity are
              examples. No model, market feed or wallet is connected.
            </p>
            <div className="summary">
              <div>
                <span>API status</span>
                {api === "ready" ? "Connected" : api === "offline" ? "Offline" : "Unexpected response"}
              </div>
              <div>
                <span>API network</span>
                {api === "ready" ? "Testnet" : "Unverified"}
              </div>
              <div>
                <span>Order routing</span>Disabled
              </div>
              <div>
                <span>Display currency</span>USD
              </div>
              <div>
                <span>Rule time zone</span>
                {config.zone}
              </div>
            </div>
            <p>Changes are stored in this browser. Avoid saving sensitive information here.</p>
            <button className="secondary" onClick={() => location.reload()}>
              <RotateCw />
              Check connection
            </button>
            <button className="subtle" onClick={() => open("reset")}>
              Reset demo data
            </button>
          </div>
        </Sheet>
      )}
      {modal === "reset" && (
        <Sheet title="Reset demo data?" close={close} center>
          <div className="sheet-body stack">
            <p>
              This resets only {config.title}, including its saved notes. The other market stays
              unchanged.
            </p>
            <div className="actions">
              <button className="secondary" onClick={close}>
                Cancel
              </button>
              <button
                className="primary"
                onClick={() => {
                  write(example);
                  setQuery("");
                  setQueryStrategy(undefined);
                  go("overview");
                  notify("Demo restored");
                }}
              >
                Reset demo
              </button>
            </div>
          </div>
        </Sheet>
      )}
      {notice && (
        <div role="status" className="toast">
          <Check size={16} />
          {notice}
        </div>
      )}
    </div>
  );
}
