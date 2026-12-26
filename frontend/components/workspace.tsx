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
  marketOf,
  homeData,
  interpret,
  symbols,
  type Market,
  id,
  label,
  makeRule,
  money,
  now,
  type Asset,
  type Item,
  type Note,
  type Rule,
} from "../lib/demo";
import { Coin, Mark } from "./art";
import { stockExample } from "../lib/stocks";
import {
  combine,
  defaults,
  followed,
  preferences,
  preferenceKey,
  workspaceKey,
  type Preferences,
} from "../lib/preferences";
import { Language, useText } from "./language";
import { Profile } from "./profile";
import { SideNav, nav } from "./navigation";
import { Performance, Replay } from "./performance";
import { Heading, Brief, Events, Strategies, Status, MarketDigest } from "./overview";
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
const formatDate = (date: number, language: string) =>
  new Date(date).toLocaleDateString(language, {
    weekday: "long",
    month: "long",
    day: "numeric",
    timeZone: "Asia/Hong_Kong",
  });

export function Workspace({ api }: { api: Api }) {
  const [prefs, setPrefs] = useState<Preferences>(defaults);
  const [storageError, storageFail] = useState(false);
  useEffect(() => {
    try {
      setPrefs(preferences(JSON.parse(localStorage.getItem(preferenceKey) ?? "null")));
    } catch {
      storageFail(true);
    }
  }, []);
  useEffect(() => {
    document.documentElement.lang = prefs.language;
    document.title =
      prefs.language === "zh-CN" ? "PingAI · 投资工作区" : "PingAI · Investment workspace";
  }, [prefs.language]);
  function update(next: Preferences) {
    setPrefs(next);
    try {
      localStorage.setItem(preferenceKey, JSON.stringify(next));
    } catch {
      storageFail(true);
    }
  }
  return (
    <Language.Provider value={prefs.language}>
      <WorkspaceView api={api} prefs={prefs} update={update} preferenceError={storageError} />
    </Language.Provider>
  );
}

function WorkspaceView({
  api,
  prefs,
  update,
  preferenceError,
}: {
  api: Api;
  prefs: Preferences;
  update: (next: Preferences) => void;
  preferenceError: boolean;
}) {
  const tr = useText();
  const [route, setRoute] = useState("overview");
  const selected = followed(prefs.interest);
  const [seeds] = useState(() => ({
    stocks: prepare(stockExample, "stocks"),
    crypto: prepare(cryptoExample, "crypto"),
  }));
  const [example] = useState(() => combine(seeds.stocks, seeds.crypto));
  const [data, write] = useState<Studio>(example);
  const [loaded, load] = useState(false);
  const [asOf, setTime] = useState(Date.UTC(2026, 11, 25));

  const [modal, open] = useState("");
  const [collapsed, collapse] = useState(false);
  const [mobile, menu] = useState(false);
  const [trial, setTrial] = useState<Trial>(() => newTrial("", true));
  const [job, setJob] = useState<Job>();
  const [chosenJob, focusJob] = useState("");
  const [asset, select] = useState<Asset>("NVDA");
  const [draft, setDraft] = useState<Rule>(makeRule("NVDA"));
  const [event, setEvent] = useState<Item>();
  const [query, setQuery] = useState("");
  const [queryStrategy, setQueryStrategy] = useState<string>();
  const [note, setNote] = useState<Note>();
  const [notice, notify] = useState("");
  const [storageError, storageFail] = useState(false);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(workspaceKey);
      function legacy(m: Market) {
        const raw = localStorage.getItem(markets[m].storage);
        return raw ? { ...seeds[m], ...JSON.parse(raw) } : seeds[m];
      }
      write(saved ? JSON.parse(saved) : combine(legacy("stocks"), legacy("crypto")));
    } catch {
      storageFail(true);
    }
    const sync = () => setRoute(parseRoute(location.hash).route);
    sync();
    window.addEventListener("hashchange", sync);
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
      window.removeEventListener("hashchange", sync);
      wide.removeEventListener("change", clearMenu);

      window.removeEventListener("keydown", keys);
    };
  }, [seeds]);
  useEffect(() => {
    open("");
    menu(false);
    window.scrollTo(0, 0);
  }, [route]);
  useEffect(() => {
    if (loaded && !storageError)
      try {
        localStorage.setItem(workspaceKey, JSON.stringify(data));
      } catch {
        storageFail(true);
      }
  }, [data, loaded, storageError]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(t);
  }, [notice]);
  const current = data.strategies.find((s) => "strategy/" + s.id === route);
  const source = data.trials.find((t) => t.id === current?.trialId);
  const currentPage = nav.find(([k]) => k === route);
  const view = current ? "detail" : (currentPage?.[0] ?? "overview");
  const home = homeData(data, selected);
  const onHome = view === "overview";
  const market = current ? marketOf(current.symbol) : onHome ? selected[0] : "stocks";
  const config = markets[market];
  const close = () => open("");
  function go(to: string) {
    close();
    menu(false);

    const next = "#" + to;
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
    scope?: Market,
  ) {
    const linked = (values.strategies ?? data.strategies).find((s) => s.id === strategy);
    const tagged = scope ?? (linked ? marketOf(linked.symbol) : undefined);
    const updated = {
      ...data,
      ...values,
      read: false,
      events: [{ id: id(), title, kind, detail, strategy, time: now(), market: tagged }, ...data.events],
    };
    write(updated);
    notify(title);
    close();
  }
  function marketForText(text: string) {
    const symbol = interpret(text).asset;
    return symbol ? marketOf(symbol) : undefined;
  }
  function saveNote(text: string, prev?: Note) {
    const next = { id: prev?.id ?? id(), text, date: now() };
    save(
      { notes: [next, ...data.notes.filter((n) => n.id !== prev?.id)] },
      "note",
      prev ? "Note updated" : "Note saved",
      "Saved in this browser’s notebook. No trading rules changed.",
      undefined,
      marketForText(text),
    );
  }
  function showItem(a: Asset) {
    select(a);
    open("asset");
  }
  const events = (list: Item[]) => <Events data={data} events={list} select={details} />;
  const add = (
    <button className="primary create" onClick={() => explore()}>
      <Plus /> {tr("New experiment")}
    </button>
  );
  const assetData = assets[asset];
  const totals = home.strategies.reduce((t, s) => t + (s.pnl ?? 0), 0);
  return (
    <div className={"shell " + (collapsed ? "collapsed" : "")} data-loading={!loaded}>
      <SideNav
        data={onHome ? home : data}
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
              aria-label={tr("Toggle sidebar")}
            >
              <PanelLeft />
            </button>
            <button className="icon-btn mobile" onClick={() => menu(true)} aria-label={tr("Open menu")}>
              <Menu />
            </button>
            <span className="divider" />
            {current ? (
              <button className="subtle" onClick={() => go("strategies")}>
                <ArrowLeft /> {tr("Strategies")}
              </button>
            ) : (
              <h1>{tr(currentPage?.[1] ?? "Overview")}</h1>
            )}
          </div>

          <div className="top-actions">
            <button className="mode" data-state={api} onClick={() => open("settings")}>
              <i /> {tr("Demo mode")} <ChevronDown size={13} />
            </button>
            <button
              className="icon-btn bell"
              aria-label={tr("Notifications")}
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
                <Plus /> {tr("New signal")}
              </button>
            ) : view === "notebook" ? (
              <button
                className="primary create"
                onClick={() => {
                  setNote(undefined);
                  open("note");
                }}
              >
                <Plus /> {tr("New note")}
              </button>
            ) : (
              add
            )}
          </div>
        </header>
        <div className="content">
          {(storageError || preferenceError) && (
            <div className="hint">
              {tr("Local storage unavailable. Changes will not persist after refresh.")}
            </div>
          )}
          {view === "overview" && (
            <div className="dashboard">
              <Performance
                key={prefs.interest}
                strategies={home.strategies}
                seed={market === "stocks" ? 5 : 0}
                asOf={asOf}
              />
              <Brief market={market} data={home} ask={ask} open={() => open("brief")} />
              <MarketDigest selected={selected} show={showItem} />
              <section className="card">
                <Heading title={tr("Strategies")} action={() => go("strategies")} />
                <Strategies strategies={home.strategies.slice(0, 4)} go={go} />
              </section>
              <section className="card">
                <Heading title={tr("Recent activity")} action={() => go("activity")} />
                {events(home.events.slice(0, 4))}
              </section>
            </div>
          )}
          {view === "strategies" && <StrategyBoard data={data} go={go} commit={save} />}
          {view === "experiments" && <Experiments data={data} market={market} open={experiment} />}
          {current && (
            <>
              <div className="line detail-title">
                <div className="entity">
                  <Coin asset={current.symbol} size={42} />
                  <span>
                    <h1>{current.name}</h1>
                    <small>
                      {instrument(current.symbol)} · v{current.version} {tr("· Simulation")}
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
                    <Pencil /> {tr("Revise in lab")}
                  </button>
                  <button className="secondary" onClick={() => open("confirm")}>
                    {current.active ? <CirclePause /> : <Play />}
                    {current.active ? tr("Pause") : tr("Resume")}
                  </button>
                </div>
              </div>
              <div className="dashboard detail">
                <Performance key={current.id} strategies={[current]} asOf={asOf} seed={current.seed} />
                <section className="card padded stack">
                  <h2>{tr("Entry rule")}</h2>
                  <p className="rule">
                    {source
                      ? tr(describe(source))
                      : tr(label(current)) + tr(" from the day open", "，相对开盘价")}{" "}
                    {tr("· Buy")} <b>{money(current.amount)}</b>.
                  </p>
                  <div className="summary">
                    <div>
                      <span>{tr("Evaluate")}</span>
                      {source ? tr("Session close") : tr("Hourly close")}
                    </div>
                    <div>
                      <span>{tr("Entry limit")}</span>
                      {tr("Once per day")}
                    </div>
                    <div>
                      <span>{tr("Rule time zone")}</span>
                      {tr(config.zone)}
                    </div>
                    <div>
                      <span>{tr("Duration")}</span>
                      {source ? tr("Paper preview") : current.today ? tr("Today") : tr("30 days")}
                    </div>
                  </div>
                  <button
                    className="secondary"
                    onClick={() =>
                      ask(
                        tr(
                          "Why did " + current.name + " behave this way?",
                          "为什么 " + current.name + " 会有这样的表现？",
                        ),
                        current.id,
                      )
                    }
                  >
                    <Mark size={18} /> {tr("Ask PingAI")}
                  </button>
                </section>
                <section className="card padded">
                  {source ? (
                    <>
                      <button className="subtle source-btn" onClick={() => experiment(source)}>
                        {tr("View source experiment")} <ArrowRight />
                      </button>
                      <TrialReport t={source} />
                    </>
                  ) : (
                    <Replay rule={current} asOf={asOf} />
                  )}
                </section>
                <section className="card">
                  <Heading title={tr("Strategy activity")} />
                  {events(data.events.filter((e) => e.strategy === current.id))}
                </section>
              </div>
            </>
          )}
          {view === "ai" && (
            <Assistant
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
              <Heading title={tr("Workspace history")} />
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
                      aria-label={tr("Edit note")}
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
                    {tr("Start experiment")} <ArrowRight />
                  </button>
                  <button className="subtle" onClick={() => ask(n.text)}>
                    {tr("Explore with PingAI")} <ArrowRight />
                  </button>
                </section>
              ))}
              {!data.notes.length && <p>{tr("Save your first idea with New note.")}</p>}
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
              undefined,
              j.market,
            );
            go("signals");
          }}
        />
      )}
      {modal === "experiment" && (
        <ExperimentSheet
          initial={trial}
          market={trial.stock ? "stocks" : "crypto"}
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
                  market: t.rule ? marketOf(t.rule.symbol) : marketForText(t.idea),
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
              undefined,
              marketOf(rule.symbol),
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
        <Sheet title={tr("Notifications")} close={close}>
          {events((onHome ? home : data).events.slice(0, 6))}
          <button className="secondary inset" onClick={() => go("activity")}>
            {tr("All activity")} <ChevronRight />
          </button>
        </Sheet>
      )}
      {modal === "brief" && (
        <Sheet title={tr("Daily brief")} close={close}>
          <div className="sheet-body stack">
            <small>
              {formatDate(asOf, prefs.language)} {tr("· Demo snapshot")}
            </small>
            <h2>
              {money(totals, true)} {tr("total net P&L")}
            </h2>
            <p>
              {home.strategies.reduce((a, b) => ((a.pnl ?? 0) > (b.pnl ?? 0) ? a : b)).name}{" "}
              {tr("is your top contributor.")} {config.highlight}
              {tr(
                "’s latest signal did not create another entry because its daily limit was already reached.",
              )}
            </p>
            <div className="summary">
              {home.strategies.map((s) => (
                <div key={s.id}>
                  <span>{s.name}</span>
                  <b>{s.pnl === null ? tr("No fills") : money(s.pnl, true)}</b>
                </div>
              ))}
            </div>
            <button
              className="primary"
              onClick={() =>
                ask(
                  tr(
                    "Why didn’t " + config.highlight + " buy again?",
                    "为什么 " + config.highlight + " 没有再次买入？",
                  ),
                )
              }
            >
              {tr("Explore the")} {config.highlight} {tr("signal")} <ArrowRight />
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
            <small>
              {asset} {tr("· Sample price and change since day open")}
            </small>
            <button className="secondary" onClick={() => newSignal(asset)}>
              {tr("Track a signal")} <ArrowRight />
            </button>
            <button
              className="primary"
              onClick={() =>
                explore(tr("Buy " + asset + " when it drops 3%", asset + " 下跌 3% 就买入"))
              }
            >
              {tr("Test a")} {asset} {tr("idea")} <Plus />
            </button>
          </div>
        </Sheet>
      )}
      {modal === "watch" && (
        <Sheet title={tr("Edit watchlist")} close={close} center>
          <div className="sheet-body stack">
            <p>{tr("Select assets to show in the sidebar.")}</p>
            {symbols
              .filter((s) => !onHome || selected.includes(marketOf(s)))
              .map((s) => (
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
              {tr("Done")}
            </button>
          </div>
        </Sheet>
      )}
      {modal === "note" && (
        <Sheet title={note ? tr("Edit note") : tr("New note")} close={close} center>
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
              aria-label={tr("Note text")}
              rows={6}
              required
              maxLength={1500}
              defaultValue={note?.text}
              placeholder={tr("Capture a thought or an assumption…")}
            />
            <div className="actions">
              {note && (
                <button className="secondary" type="button" onClick={() => open("delete")}>
                  <Trash2 />
                  {tr("Delete")}
                </button>
              )}
              <button className="primary">{tr("Save note")}</button>
            </div>
          </form>
        </Sheet>
      )}
      {modal === "delete" && note && (
        <Sheet title={tr("Delete this note?")} close={close} center>
          <div className="sheet-body actions">
            <button className="secondary" onClick={close}>
              {tr("Cancel")}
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
              {tr("Delete note")}
            </button>
          </div>
        </Sheet>
      )}
      {modal === "profile" && (
        <Profile
          value={prefs}
          close={close}
          save={(next) => {
            update(next);
            close();
            menu(false);
          }}
        />
      )}
      {modal === "settings" && (
        <Sheet title={tr("Workspace settings")} close={close}>
          <div className="sheet-body stack">
            <button className="secondary" onClick={() => open("profile")}>
              {tr("Profile & preferences")} <ChevronRight />
            </button>
            <h2>{tr("Demo mode")}</h2>
            <p>
              {tr(
                "This is a local interface preview. Prices, performance, positions and activity are examples. No model, market feed or wallet is connected.",
              )}
            </p>
            <div className="summary">
              <div>
                <span>{tr("API status")}</span>
                {api === "ready"
                  ? tr("Connected")
                  : api === "offline"
                    ? tr("Offline")
                    : tr("Unexpected response")}
              </div>
              <div>
                <span>{tr("API network")}</span>
                {api === "ready" ? tr("Testnet") : tr("Unverified")}
              </div>
              <div>
                <span>{tr("Order routing")}</span>
                {tr("Disabled")}
              </div>
              <div>
                <span>{tr("Display currency")}</span>
                {tr("USD")}
              </div>
              <div>
                <span>{tr("Rule time zone")}</span>
                {tr("By instrument", "按交易标的确定")}
              </div>
            </div>
            <p>{tr("Changes are stored in this browser. Avoid saving sensitive information here.")}</p>
            <button className="secondary" onClick={() => location.reload()}>
              <RotateCw />
              {tr("Check connection")}
            </button>
            <button className="subtle" onClick={() => open("reset")}>
              {tr("Reset demo data")}
            </button>
          </div>
        </Sheet>
      )}
      {modal === "reset" && (
        <Sheet title={tr("Reset demo data?")} close={close} center>
          <div className="sheet-body stack">
            <p>
              {tr(
                "Reset saved demo records for both markets, including notes and experiments? Your profile preferences will stay unchanged.",
              )}
            </p>
            <div className="actions">
              <button className="secondary" onClick={close}>
                {tr("Cancel")}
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
                {tr("Reset demo")}
              </button>
            </div>
          </div>
        </Sheet>
      )}
      {notice && (
        <div role="status" className="toast">
          <Check size={16} />
          {tr(notice)}
        </div>
      )}
    </div>
  );
}
