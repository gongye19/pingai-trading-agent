"use client";

import { useEffect, useState, useRef } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Columns3,
  FlaskConical,
  CirclePause,
  Menu,
  PanelLeft,
  Pencil,
  Play,
  Plus,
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
import { Notebook } from "./notebook";
import { approvedContext, attachment, removeNote } from "../lib/notebook";
import { Account } from "./profile";
import { SideNav, nav } from "./navigation";
import { Performance, Replay } from "./performance";
import { Heading, Events, Strategies, Status } from "./overview";
import { MarketUpdates } from "./home";
import { Watchlist } from "./watchlist";
import { SignalFeed } from "./signal-feed";
import { TradingAccounts } from "./accounts";
import { Activity } from "./activity";
import { Operator } from "./operator";
import { appendTurn, sessionFacts, migrateEvents, type Session, type Scope } from "../lib/sessions";
import { Assistant } from "./assistant";
import { respond, scopeName } from "../lib/chat";
import { StrategyBoard, LiveDetail } from "./board";
import { ExperimentPage, Experiments, TrialReport, propose } from "./experiments";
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
  const [jobTarget, setJobTarget] = useState<{ id: string; run?: number }>({ id: "" });
  const chosenJob = jobTarget.id;
  function focusJob(id: string, run?: number) {
    setJobTarget({ id, run });
  }
  const [asset, select] = useState<Asset>("NVDA");
  const [draft, setDraft] = useState<Rule>(makeRule("NVDA"));
  const [event, setEvent] = useState<Item>();
  const sessions = data.sessions ?? [];
  const session = sessions.find((s) => s.id === data.activeSession);
  const fromOperator = useRef(false);
  const [resetId, resetOperator] = useState(0);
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
      const initial: Studio = saved ? JSON.parse(saved) : combine(legacy("stocks"), legacy("crypto"));
      write({ ...initial, events: migrateEvents(initial.events, initial.read) });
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
  const currentPage = nav.find(([k]) => k === (route.startsWith("notebook/") ? "notebook" : route));
  const [section, ref, action] = route.split("/");
  const deployment =
    section === "deployment"
      ? data.deployments.find((d) => (d.previewId ?? d.paperId) === ref)
      : undefined;
  const selectedTrial =
    section === "experiment"
      ? ref === "new"
        ? trial
        : data.trials.find((t) => t.id === ref)
      : undefined;
  const view = current
    ? "detail"
    : deployment
      ? "deployment"
      : section === "experiment"
        ? "experiment"
        : route === "experiments"
          ? "experiments"
          : (currentPage?.[0] ?? "overview");
  const inStudio = view === "strategies" || view === "experiments";
  const returnTo =
    section === "experiment" && !["board", "publish"].includes(action) ? "experiments" : "strategies";
  const home = homeData({ ...data, strategies: data.strategies.filter((s) => !s.archived) }, selected);
  const onHome = view === "overview";
  const market = current ? marketOf(current.symbol) : onHome ? selected[0] : "stocks";
  const config = markets[market];
  const close = () => open("");
  function go(to: string) {
    close();
    menu(false);

    if (to.startsWith("strategy/") && !fromOperator.current) {
      const strategy = data.strategies.find((s) => s.id === to.slice(9));
      if (strategy) log(tr("Strategy opened", "查看策略"), strategy.name, "Strategies");
    }
    const next = "#" + to;
    if (location.hash !== next) location.hash = next;
    else window.scrollTo(0, 0);
  }
  function log(
    title: string,
    detail: string,
    area: string,
    actor: Item["actor"] = "user",
    values: Partial<Studio> = {},
  ) {
    if (fromOperator.current && actor === "user") {
      write((prev) => ({ ...prev, ...values }));
      return;
    }
    const entry: Item = {
      id: id(),
      title,
      detail,
      area,
      time: now(),
      kind: "update",
      actor,
      seen: true,
    };
    write((prev) => ({ ...prev, ...values, events: [entry, ...prev.events] }));
  }
  function savePreferences(next: Preferences) {
    log(
      tr("Preferences saved", "偏好设置已保存"),
      [
        prefs.language !== next.language ? next.language : "",
        prefs.interest !== next.interest ? next.interest : "",
        JSON.stringify(prefs.connections) !== JSON.stringify(next.connections)
          ? tr("Connection preferences", "连接偏好")
          : "",
      ]
        .filter(Boolean)
        .join(" · ") || tr("Profile", "个人资料"),
      tr("Settings", "设置"),
    );
    update(next);
    close();
  }
  function choose(activeSession?: string) {
    write((prev) => ({ ...prev, activeSession }));
    go("ai");
  }
  function ask(question: string, scope?: Scope) {
    if (!question) {
      choose();
      return;
    }
    const base: Session = (!scope && session) || {
      id: id(),
      title: "",
      turns: [],
      scope: scope ?? { entry: "workspace" },
    };
    const next = appendTurn(
      base,
      respond(
        base,
        question,
        sessionFacts(base.scope, data),
        tr,
        approvedContext(data.notes, base.scope),
      ),
    );
    log(
      base.turns.length ? tr("Follow-up answered", "已回复追问") : tr("Session started", "已创建会话"),
      scopeName(base.scope, tr),
      "AI Workspace",
      "ai",
      {
        sessions: [next, ...sessions.filter((s) => s.id !== base.id)],
        activeSession: next.id,
      },
    );
    if (view !== "ai") go("ai");
  }
  function editSession(title?: string) {
    if (!session) return;
    log(
      title ? tr("Session renamed", "会话已重命名") : tr("Session deleted", "会话已删除"),
      scopeName(session.scope, tr),
      "AI Workspace",
      "user",
      {
        sessions: title
          ? sessions.map((s) => (s.id === session.id ? { ...s, title } : s))
          : sessions.filter((s) => s.id !== session.id),
        activeSession: title ? session.id : undefined,
      },
    );
  }
  function details(e: Item) {
    if (!e.seen)
      write((prev) => ({
        ...prev,
        events: prev.events.map((item) => (item.id === e.id ? { ...item, seen: true } : item)),
      }));
    setEvent(e);
    open("event");
  }
  function experiment(t: Trial) {
    if (t.state === "Completed" && !fromOperator.current)
      log(tr("Experiment opened", "查看实验结果"), trialTitle(t), "Experiments");
    if (!t.id) setTrial(t);
    go("experiment/" + (t.id || "new"));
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
    const entry: Item = {
      id: id(),
      title,
      kind,
      detail,
      strategy,
      time: now(),
      market: tagged,
      actor: "user",
      seen: true,
    };
    if (fromOperator.current) write((prev) => ({ ...prev, ...values }));
    else write((prev) => ({ ...prev, ...values, events: [entry, ...prev.events] }));
    notify(title);
    close();
  }
  function marketForText(text: string) {
    const symbol = interpret(text).asset;
    return symbol ? marketOf(symbol) : undefined;
  }
  function saveNote(text: string, title?: string) {
    const item = { id: id(), text, title, date: now() };
    save(
      { notes: [item, ...data.notes] },
      "note",
      "Note saved",
      "Saved in this browser’s notebook. No trading rules changed.",
      undefined,
      marketForText(text),
    );
    if (view === "notebook") go("notebook/" + item.id);
  }
  function updateNote(item: Note, label?: string) {
    write((prev) => {
      const notes = prev.notes.some((x) => x.id === item.id)
        ? prev.notes.map((x) => (x.id === item.id ? item : x))
        : [item, ...prev.notes];
      if (!label) return { ...prev, notes };
      const entry: Item = {
        id: id(),
        time: now(),
        kind: "note",
        title: label,
        detail: tr("Notebook updated locally.", "笔记已在本地更新。"),
        area: "Notebook",
        actor: "user",
        seen: true,
      };
      return { ...prev, notes, events: [entry, ...prev.events] };
    });
  }
  function handoff(action: "chat" | "experiment" | "signal", text: string, n: Note) {
    if (action === "chat") ask(text, { entry: "notebook", note: n.id, excerpt: text });
    else if (action === "signal") startJob({ ...jobFrom(text), noteId: n.id });
    else experiment({ ...propose(text, market), noteId: n.id });
  }
  function bookNavigate(path: string) {
    const [kind, target, run] = path.split("/");
    if (kind === "chat") choose(target);
    else if (kind === "job") {
      focusJob(target, Number(run) || undefined);
      go("signals");
    } else go(path);
  }
  const linkedId = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const linkedNote = data.notes.find((n) => n.id === linkedId);
  function showItem(a: Asset) {
    log(tr("Price details opened", "查看行情详情"), a, "Watchlist");
    select(a);
    open("asset");
  }
  const events = (list: Item[]) => <Events data={data} events={list} select={details} />;
  const assetData = assets[asset];
  return (
    <div className={"shell " + (collapsed ? "collapsed" : "")} data-loading={!loaded}>
      <SideNav
        account={(tab) => {
          menu(false);
          open(tab);
        }}
        route={route}
        go={go}
        prefs={prefs}
        change={savePreferences}
        api={api}
        unread={data.events.filter((e) => !e.seen).length}
        mobile={mobile}
        hide={() => menu(false)}
      />
      <main inert={mobile} data-view={view}>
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
            {current || deployment || view === "experiment" ? (
              <button className="subtle" onClick={() => go(returnTo)}>
                <ArrowLeft /> {tr("Strategies")} /{" "}
                {returnTo === "experiments" ? tr("Experiments") : tr("Board", "看板")}
              </button>
            ) : (
              <h1>{inStudio ? tr("Strategies") : tr(currentPage?.[1] ?? "Overview")}</h1>
            )}
            {inStudio && (
              <div className="studio-tabs" role="group" aria-label={tr("Strategy views", "策略视图")}>
                <button
                  data-tab="experiments"
                  aria-pressed={view === "experiments"}
                  onClick={() => go("experiments")}
                >
                  <FlaskConical />
                  {tr("Experiments")}
                </button>
                <button
                  data-tab="strategies"
                  aria-pressed={view === "strategies"}
                  onClick={() => go("strategies")}
                >
                  <Columns3 />
                  {tr("Board", "看板")}
                </button>
              </div>
            )}
          </div>

          <div className="top-actions">
            <span className="mode" data-state={api}>
              <i /> {tr("Demo mode")}
            </span>
          </div>
        </header>
        <div className="content">
          {(storageError || preferenceError) && (
            <div className="hint">
              {tr("Local storage unavailable. Changes will not persist after refresh.")}
            </div>
          )}
          {view === "overview" && (
            <>
              <div className="dashboard home-grid">
                <Watchlist
                  asOf={asOf}
                  choice={data.watchSymbol}
                  select={(watchSymbol) =>
                    log(tr("Chart changed", "已切换行情"), watchSymbol, "Watchlist", "user", {
                      watchSymbol,
                    })
                  }
                  onRange={(symbol, range) =>
                    log(
                      tr("Chart period changed", "已切换图表区间"),
                      symbol + " · " + range,
                      "Watchlist",
                    )
                  }
                  watch={home.watch}
                  show={showItem}
                  edit={() => open("watch")}
                />
                <MarketUpdates
                  key={prefs.interest}
                  selected={selected}
                  show={showItem}
                  ask={(q) => ask(q, { entry: "market", markets: selected })}
                  onQuestion={() =>
                    log(
                      tr("Market question answered", "已回复市场提问"),
                      tr("Demo snapshot", "示例行情"),
                      tr("Market updates", "市场资讯"),
                      "ai",
                    )
                  }
                />
              </div>
              <div className="dashboard home-bottom">
                <section className="card">
                  <Heading title={tr("Strategies")} action={() => go("strategies")} />
                  <Strategies strategies={home.strategies.slice(0, 4)} go={go} />
                </section>
                <SignalFeed
                  key={"feed-" + prefs.interest}
                  asOf={asOf}
                  jobs={home.jobs}
                  signals={home.signals}
                  onArrival={(items) => {
                    const entries = items.map((m): Item => ({
                      id: "feed:" + m.key,
                      title: m.title,
                      detail: m.detail,
                      area: "Signals",
                      kind: "signal",
                      actor: "system",
                      seen: false,
                      time: now(),
                    }));
                    write((prev) => {
                      const fresh = entries.filter((e) => !prev.events.some((old) => old.id === e.id));
                      return fresh.length
                        ? { ...prev, read: false, events: [...fresh, ...prev.events] }
                        : prev;
                    });
                  }}
                  onRead={(key) =>
                    write((prev) => ({
                      ...prev,
                      events: prev.events.map((e) =>
                        e.id === "feed:" + key ? { ...e, seen: true } : e,
                      ),
                    }))
                  }
                  show={(ref) => {
                    focusJob(ref);
                    go("signals");
                  }}
                />
              </div>
            </>
          )}
          {view === "strategies" && <StrategyBoard data={data} go={go} commit={save} />}
          {view === "experiments" && <Experiments data={data} market={market} open={experiment} />}
          {view === "experiment" && loaded && selectedTrial && (
            <ExperimentPage
              key={route}
              requestPublish={action === "publish"}
              initial={selectedTrial}
              market={selectedTrial.stock ? "stocks" : "crypto"}
              data={data}
              go={bookNavigate}
              record={(t) => {
                write((prev) => ({
                  ...prev,
                  trials: [t, ...prev.trials.filter((x) => x.id !== t.id)],
                  read: false,
                  events: [
                    {
                      id: id(),
                      actor: "user",
                      seen: true,
                      title: "Experiment · " + t.state,
                      market: t.rule ? marketOf(t.rule.symbol) : marketForText(t.idea),
                      kind: "update",
                      time: now(),
                      detail: trialTitle(t) + " · " + t.idea,
                    },
                    ...prev.events,
                  ],
                }));
                if (t.state === "Completed" && t.id !== ref) {
                  const next = "experiment/" + t.id;
                  history.replaceState(null, "", "#" + next);
                  setRoute(next);
                }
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
          {view === "experiment" && loaded && !selectedTrial && (
            <p className="empty">{tr("Experiment unavailable", "找不到这个实验")}</p>
          )}
          {deployment && <LiveDetail data={data} deployment={deployment} go={go} commit={save} />}
          {current && (
            <>
              <div className="line detail-title">
                <div className="entity">
                  <Coin asset={current.symbol} size={42} />
                  <span>
                    <h1>{current.name}</h1>
                    {source?.noteId && data.notes.some((n) => n.id === source.noteId) && (
                      <button className="subtle" onClick={() => go("notebook/" + source.noteId)}>
                        {tr("Source note", "来源笔记")}
                      </button>
                    )}
                    <small>
                      {instrument(current.symbol)} · v{current.version} {tr("· Simulation")}
                    </small>
                  </span>
                  {current.archived ? (
                    <span className="tag">{tr("Archived", "已废弃")}</span>
                  ) : (
                    <Status active={current.active} />
                  )}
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
                  <button
                    disabled={current.archived}
                    data-toggle-strategy={current.id}
                    className="secondary"
                    onClick={() => open("confirm")}
                  >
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
                        { entry: "strategy", strategy: current.id },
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
                      <p className="hint">
                        {tr(
                          "Source backtest · No paper trades recorded yet.",
                          "来源实验回测 · 暂无发布后的模拟成交。",
                        )}
                      </p>
                      <TrialReport key={source.id} t={source} />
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
              openNote={(id) => go("notebook/" + id)}
              key={session?.id ?? "new"}
              session={session}
              sessions={sessions}
              choose={choose}
              edit={editSession}
              send={ask}
              notes={data.notes}
              note={saveNote}
              explore={(q) =>
                linkedNote
                  ? handoff("experiment", q, linkedNote)
                  : experiment({ ...propose(q, market), sessionId: session?.id })
              }
              signal={(q) =>
                linkedNote
                  ? handoff("signal", q, linkedNote)
                  : startJob({ ...jobFrom(q), sessionId: session?.id })
              }
            />
          )}
          {view === "signals" && (
            <Signals
              go={bookNavigate}
              key={chosenJob + "-" + data.jobs.find((j) => j.id === chosenJob)?.version}
              focus={chosenJob}
              focusRun={jobTarget.run}
              market={market}
              data={data}
              start={startJob}
              commit={save}
              experiment={(idea, job, source) =>
                experiment({
                  ...propose(idea, job.market ?? market),
                  signalSource: source,
                  sessionId: job.sessionId,
                  noteId: job.noteId,
                })
              }
              price={() => newSignal()}
            />
          )}
          {view === "accounts" && (
            <TradingAccounts
              go={go}
              configured={!!prefs.connections?.address}
              settings={() => open("settings")}
            />
          )}
          {view === "activity" && (
            <Activity
              data={data}
              select={details}
              markAll={() =>
                write((prev) => ({
                  ...prev,
                  read: true,
                  events: prev.events.map((e) => ({ ...e, seen: true })),
                }))
              }
            />
          )}
          {view === "notebook" && (
            <Notebook
              data={data}
              selected={ref}
              go={bookNavigate}
              newNote={() => {
                setNote(undefined);
                open("note");
              }}
              remove={(n) => {
                setNote(n);
                open("delete");
              }}
              save={updateNote}
              handoff={handoff}
            />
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
      {modal === "confirm" && current && !current.archived && (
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
              {
                signals: [
                  { id: id(), symbol, direction, pct, active: true, createdAt: Date.now() },
                  ...data.signals,
                ],
              },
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
            <p>{tr("Select assets to show on your overview.", "选择要在首页自选列表中展示的标的。")}</p>
            {symbols
              .filter((s) => !onHome || selected.includes(marketOf(s)))
              .map((s) => (
                <button
                  className="line pick"
                  key={s}
                  data-watch={s}
                  aria-pressed={data.watch.includes(s)}
                  onClick={() => {
                    const remove = data.watch.includes(s);
                    log(
                      remove
                        ? tr("Removed from watchlist", "已移出自选")
                        : tr("Added to watchlist", "已加入自选"),
                      s,
                      "Watchlist",
                      "user",
                      {
                        watch: remove ? data.watch.filter((a) => a !== s) : [...data.watch, s],
                      },
                    );
                  }}
                >
                  <span className="entity">
                    <Coin asset={s} size={27} />
                    {assets[s].name}
                  </span>
                  {data.watch.includes(s) && <Check />}
                </button>
              ))}
            <button data-watch-done className="primary" onClick={close}>
              {tr("Done")}
            </button>
          </div>
        </Sheet>
      )}
      {modal === "note" && (
        <Sheet title={tr("New note")} close={close} center>
          <form
            className="sheet-body stack"
            onSubmit={(e) => {
              e.preventDefault();
              const fields = new FormData(e.currentTarget);
              const text = String(fields.get("body")).trim();
              if (text) saveNote(text, String(fields.get("title")).trim() || undefined);
            }}
          >
            <input
              name="title"
              maxLength={100}
              aria-label={tr("Title", "标题")}
              placeholder={tr("Title (optional)", "标题（选填）")}
            />
            <textarea
              name="body"
              aria-label={tr("Note text")}
              rows={7}
              autoFocus
              required
              maxLength={50000}
              placeholder={tr("Capture a thought or an assumption…")}
            />
            <div className="actions">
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
              onClick={async () => {
                if (note.file)
                  try {
                    await attachment(note.id, null);
                  } catch {
                    notify(tr("Could not delete attachment.", "无法删除附件。"));
                    return;
                  }
                save(
                  { notes: removeNote(data.notes, note.id) },
                  "note",
                  "Note deleted",
                  "Removed a local notebook entry.",
                );
                go("notebook");
              }}
            >
              {tr("Delete note")}
            </button>
          </div>
        </Sheet>
      )}
      {(modal === "profile" || modal === "settings") && (
        <Account
          initialTab={modal}
          value={prefs}
          api={api}
          reset={() => open("reset")}
          close={close}
          save={savePreferences}
        />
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
                onClick={async () => {
                  try {
                    await Promise.all(
                      data.notes.filter((n) => n.file).map((n) => attachment(n.id, null)),
                    );
                  } catch {
                    notify(tr("Could not clear attachments.", "无法清除附件。"));
                    return;
                  }
                  write({
                    ...example,
                    events: [
                      {
                        id: id(),
                        title: tr("Demo restored"),
                        kind: "update",
                        time: now(),
                        detail: tr("Demo restored"),
                        actor: "user",
                        seen: true,
                      },
                      ...migrateEvents(example.events, example.read),
                    ],
                  });
                  resetOperator((x) => x + 1);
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
      <Operator
        context={
          current?.name ??
          deployment?.name ??
          (selectedTrial
            ? trialTitle(selectedTrial) || tr("New experiment")
            : view === "experiments"
              ? tr("Experiments")
              : view === "strategies"
                ? tr("Strategy board", "策略看板")
                : tr(currentPage?.[1] ?? "Overview"))
        }
        dispatch={(action) => {
          fromOperator.current = true;
          try {
            action();
          } finally {
            fromOperator.current = false;
          }
        }}
        key={resetId}
        data={data}
        selected={selected}
        record={(title, detail) => log(title, detail, tr("Workspace assistant", "全局助手"), "ai")}
      />
      {notice && (
        <div role="status" className="toast">
          <Check size={16} />
          {tr(notice)}
        </div>
      )}
    </div>
  );
}
