"use client";
import { IdeaList } from "./ideas";

import { publishedStrategy } from "../lib/strategy-board";

import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Check } from "lucide-react";
import { useOps, useOperations, OpsContext } from "./operations";
import { bootstrap, type AccountData } from "../lib/persist";
import { IdentityContext } from "./memory";
import { marketOf, type Market, type Item, type Note } from "../lib/demo";
import { type SettingsTab, type Preferences } from "../lib/preferences";
import { usePreferences } from "./use-preferences";
import { Language, useText } from "./language";
import { Notebook } from "./notebook";
import { Account } from "./profile";
import { SideNav, nav } from "./navigation";
import { HomeOverview } from "./home";
import { SignalBell } from "./signal-bell";
import { browserDeliveries, markSignalsRead, signalTarget } from "../lib/signal-inbox";
import { TradingAccounts } from "./accounts";
import { WatchList } from "./watch-list";
import { Activity } from "./activity";
import { localEvent } from "../lib/events";
import { useResearch } from "./use-research";
import { reportIdeas, reportTrials } from "../lib/sessions";
import { Assistant } from "./assistant";
import { StrategyBoard } from "./board";
import { Experiments } from "./experiments";
import { newTrial, trialTitle, type Trial, type Studio } from "../lib/studio";
import { EventDetail, Finder } from "./panels";
import { useStudio } from "./use-studio";
import { useRoute } from "./use-route";
import { useChat } from "./use-chat";
import { Topbar } from "./topbar";

import { ExperimentView } from "./experiment-view";
import { ConfirmSheet } from "./workspace-sheets";
import { useNoteActions, cancelTrial } from "./use-local-actions";
import { routeView } from "../lib/route-view";
import { useSignalsView } from "./use-signals-view";

type Api = "ready" | "offline" | "unexpected";

export function Workspace({ api }: { api: Api }) {
  const [identity, setIdentity] = useState<AccountData | undefined>(
    api === "ready" ? undefined : { enabled: false },
  );
  useEffect(() => {
    const changed = (e: StorageEvent) => {
      if (e.key === "pingai-account-change") location.reload();
    };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);
  const [unavailable, fail] = useState(false);
  useEffect(() => {
    if (api === "ready")
      void bootstrap()
        .then(setIdentity)
        .catch(() => fail(true));
  }, [api]);
  const operations = useOperations(!!identity?.enabled, identity?.id);
  const { prefs, update, storageError } = usePreferences(identity);
  if (!identity)
    return (
      <main data-state={api} className="padded">
        {unavailable ? (
          <button className="secondary" onClick={() => location.reload()}>
            Workspace unavailable · Retry
          </button>
        ) : (
          "PingAI …"
        )}
      </main>
    );
  return (
    <OpsContext.Provider value={operations}>
      <IdentityContext.Provider value={identity}>
        <Language.Provider value={prefs.language}>
          <WorkspaceView
            identity={identity}
            api={api}
            prefs={prefs}
            update={update}
            preferenceError={storageError}
          />
        </Language.Provider>
      </IdentityContext.Provider>
    </OpsContext.Provider>
  );
}

function WorkspaceView({
  identity,
  api,
  prefs,
  update,
  preferenceError,
}: {
  api: Api;
  identity: AccountData;
  prefs: Preferences;
  update: (next: Preferences) => boolean;
  preferenceError: boolean;
}) {
  const tr = useText();
  const [query, search] = useState("");
  const [modal, open] = useState("");
  const [collapsed, collapse] = useState(false);
  const [mobile, menu] = useState(false);
  const openSearch = useCallback(() => open("search"), []);
  const closeMenu = useCallback(() => menu(false), []);
  const { route, settings, setSettings } = useRoute(openSearch, closeMenu);
  const { data, write, loaded, storageError, syncError } = useStudio(identity);
  const ai = useResearch(data.trials, write);
  const remote = useOps();
  useEffect(() => {
    if (!loaded) return;
    write((prev) => {
      if (!prev.sessions) return prev;
      const ideas = reportIdeas(prev.sessions, remote.items, tr);
      const sessions = reportTrials(ideas ?? prev.sessions, prev.trials, tr) ?? ideas;
      return sessions ? { ...prev, sessions } : prev;
    });
    // Retry deferred deliveries when the pending chat turn resolves or history is restored.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, remote.items, data.sessions, data.trials, write]);
  const [event, setEvent] = useState<Item>();
  const [note, setNote] = useState<Note>();
  const [notice, notify] = useState("");
  useEffect(() => {
    open("");
    menu(false);
    window.scrollTo(0, 0);
  }, [route, settings]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(t);
  }, [notice]);
  useEffect(() => search(""), [route]);

  // What the route points at.
  const currentPage = nav.find(([k]) => k === (route.startsWith("notebook/") ? "notebook" : route));
  const {
    ref,
    trial: selectedTrial,
    view,
    returnTo,
  } = routeView(route, data, undefined, currentPage?.[0]);
  const [experimentTab, setExperimentTab] = useState<"ideas" | "strategies">("ideas");
  const close = () => open("");
  const signals = useSignalsView({ go, search, view });
  const { focus: focusJob } = signals;
  function showServer(kind: string, ref: string) {
    if (kind === "idea" || kind === "experiment")
      setExperimentTab(kind === "idea" ? "ideas" : "strategies");
    signals.showServer(kind, ref);
  }
  const chat = useChat({ data, log, ai, view, go, choose });
  const { session, sessions, linkedTrials } = chat;
  function stopRun(t: Trial) {
    void cancelTrial(t).catch(() =>
      notify(tr("Could not cancel. Try again.", "取消失败，请重试。")),
    );
  }
  const { saveNote, updateNote, deleteNote } = useNoteActions({ write, save, go, view, notify });
  const running = data.trials.filter((t) => t.state === "Running");

  function account(tab: SettingsTab) {
    menu(false);
    open("");
    const hash = "#settings/" + tab;
    if (settings) history.replaceState(history.state, "", hash);
    else history.pushState({ ...history.state, settingsFrom: route }, "", hash);
    setSettings(tab);
    window.scrollTo(0, 0);
  }
  function back() {
    if (history.state?.settingsFrom) history.back();
    else go(route);
  }
  function go(to: string) {
    close();
    menu(false);
    if (to === "experiments" && view === "experiment") setExperimentTab("strategies");
    const next = "#" + to;
    if (location.hash !== next) location.hash = next;
    else window.scrollTo(0, 0);
  }
  function log(
    title: string,
    detail: string,
    area: string,
    actor: Item["actor"] = "user",
    values: Partial<Studio> | ((prev: Studio) => Partial<Studio>) = {},
  ) {
    const entry = localEvent({ title, detail, area, kind: "update", actor });
    write((prev) => ({
      ...prev,
      ...(typeof values === "function" ? values(prev) : values),
      events: [entry, ...prev.events],
    }));
  }
  function save(
    values: Partial<Studio> | ((prev: Studio) => Partial<Studio>),
    kind: Item["kind"],
    title: string,
    detail: string,
    strategy?: string,
    scope?: Market,
  ) {
    write((prev) => {
      const patch = typeof values === "function" ? values(prev) : values;
      const linked = (patch.strategies ?? prev.strategies).find((s) => s.id === strategy);
      const market = scope ?? (linked ? marketOf(linked.symbol) : undefined);
      // SignalBell is the only path that turns new reports into unread notifications.
      const entry = localEvent({ title, kind, detail, strategy, market, actor: "user" });
      return { ...prev, ...patch, events: [entry, ...prev.events] };
    });
    notify(title);
    close();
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
    const persisted = update(next);
    if (settings && persisted) notify(tr("Changes saved", "已保存更改"));
    close();
  }
  function choose(activeSession?: string) {
    write((prev) => ({ ...prev, activeSession }));
    go("ai");
  }
  function details(e: Item) {
    setEvent(e);
    open("event");
  }

  // Account experiments.
  function experiment(t: Trial) {
    if (t.state === "Completed")
      log(tr("Experiment opened", "查看实验结果"), trialTitle(t), "Experiments");

    go("experiment/" + (t.id || "new"));
  }
  function handoff(text: string, n: Note) {
    chat.ask(text, { entry: "notebook", note: n.id, excerpt: text });
  }
  function bookNavigate(path: string) {
    const [kind, target, run] = path.split("/");
    if (kind === "chat") choose(target);
    else if (kind === "job") {
      focusJob(target, Number(run) || undefined);
      go(data.signals.some((s) => s.id === target) ? "tracking" : "signals");
    } else go(path);
  }
  const tracking = view === "tracking";
  const unreadSignals = browserDeliveries(data.events).filter((e) => !e.seen);
  const bell = loaded && (
    <SignalBell
      key={route + settings}
      data={data}
      openRemote={(e) => {
        if (e.kind === "experiment" && data.trials.some((t) => t.id === e.ref))
          go("experiment/" + e.ref);
        else if (
          remote.items.some(
            (i) =>
              i.id === e.ref &&
              (i.kind === "strategy" ? publishedStrategy(i) : i.state !== "draft"),
          )
        )
          showServer(e.kind, e.ref);
        else {
          focusJob("");
          go("activity");
          setTimeout(() => document.getElementById("event-" + e.id)?.focus(), 150);
        }
      }}
      read={(item) => {
        write((prev) => ({ ...prev, events: markSignalsRead(prev.events, item?.id) }));
        if (!item) return;
        const target = signalTarget(item, data.jobs, data.signals);
        if (!target) {
          details(item);
          return;
        }
        focusJob(target.id, target.run);
        go(target.tab === "alerts" ? "tracking" : "signals");
      }}
    />
  );
  return (
    <div
      className={"shell " + (settings ? "settings-view" : collapsed ? "collapsed" : "")}
      data-state={api}
      data-loading={!loaded}
    >
      <SideNav
        account={account}
        toggle={() => collapse(!collapsed)}
        collapsed={collapsed}
        settings={settings}
        back={back}
        route={route}
        go={(page) => {
          if (signals.target.id) focusJob("");
          go(page);
        }}
        prefs={prefs}
        change={savePreferences}
        unread={unreadSignals.length + remote.unread}
        mobile={mobile}
        hide={() => menu(false)}
      />
      {settings && (
        <Account
          bell={bell}
          tab={settings}
          value={prefs}
          save={savePreferences}
          storageError={preferenceError}
        />
      )}
      <main hidden={!!settings} inert={mobile || !!settings} data-view={view}>
        <Topbar
          view={view}
          title={tr(currentPage?.[1] ?? "Overview")}
          back={view === "experiment" ? returnTo : undefined}
          query={query}
          search={search}
          go={go}
          openMenu={() => menu(true)}
          bell={!settings && bell}
        />
        <div className="content">
          {syncError && (
            <div role="alert">
              {tr(
                "Chat history could not sync. Reload before continuing.",
                "会话同步失败，请刷新后再继续。",
              )}
            </div>
          )}
          {(storageError || preferenceError) && (
            <div className="hint">
              {tr("Local storage unavailable. Changes will not persist after refresh.")}
            </div>
          )}
          {view === "overview" && loaded && (
            <HomeOverview
              data={data}
              go={go}
              openServer={showServer}
              save={(changes) => write((prev) => ({ ...prev, ...changes }))}
              ask={(q) => chat.ask(q, { entry: "workspace" })}
            />
          )}
          {view === "strategies" && (
            <StrategyBoard
              query={query}
              key={signals.target.revision}
              trials={data.trials}
              go={go}
            />
          )}
          {view === "experiments" && (
            <section className="experiment-library">
              <header>
                <h2>{tr("Experiment history", "实验历史")}</h2>
                <div className="view-tabs" role="group" aria-label={tr("Experiments")}>
                  {(["ideas", "strategies"] as const).map((key) => (
                    <button
                      key={key}
                      aria-pressed={key === experimentTab}
                      onClick={() => {
                        setExperimentTab(key);
                        search("");
                      }}
                    >
                      {key === "ideas" ? tr("Ideas", "想法") : tr("Strategies", "策略")}
                      <span>
                        {key === "ideas"
                          ? remote.items.filter((i) => i.kind === "idea" && i.state !== "draft")
                              .length
                          : data.trials.length}
                      </span>
                    </button>
                  ))}
                </div>
              </header>
              {experimentTab === "ideas" ? (
                <IdeaList query={query} />
              ) : (
                <Experiments data={data} query={query} open={experiment} />
              )}
            </section>
          )}
          {view === "experiment" && loaded && (
            <ExperimentView
              trial={selectedTrial}
              data={data}
              stop={stopRun}
              openChat={choose}
              board={() => go("strategies")}
            />
          )}
          {view === "missing" && loaded && (
            <p className="empty">{tr("Strategy unavailable", "找不到这个策略")}</p>
          )}
          {view === "ai" && (
            <Assistant
              openServer={showServer}
              model={ai.model}
              decide={(i, approval, approve) => {
                if (session) void ai.decide(session.id, i, approval, approve);
              }}
              go={go}
              trials={linkedTrials}
              stopRun={stopRun}
              linked={
                session && (
                  <>
                    {data.jobs
                      .filter((j) => j.sessionId === session.id)
                      .map((j) => (
                        <button
                          key={j.id}
                          className="subtle"
                          onClick={() => bookNavigate("job/" + j.id)}
                        >
                          {tr("Signals")} · {j.title} <ArrowRight size={14} />
                        </button>
                      ))}
                  </>
                )
              }
              openNote={(id) => go("notebook/" + id)}
              running={
                new Set([
                  ...running.flatMap((t) => (t.sessionId ? [t.sessionId] : [])),
                  ...remote.items.flatMap((i) =>
                    i.kind === "idea" && i.state === "active" && i.session_id ? [i.session_id] : [],
                  ),
                ])
              }
              session={session}
              sessions={sessions}
              choose={choose}
              edit={chat.editSession}
              send={(q, prior) => chat.ask(q, undefined, prior)}
              stop={(turn) => {
                if (session) void ai.stop(session.id, turn);
              }}
              notes={data.notes}
              note={saveNote}
            />
          )}
          {(view === "signals" || tracking) && (
            <WatchList
              key={view + signals.target.revision}
              tracking={tracking}
              query={query}
              ask={() => choose()}
            />
          )}
          {(tracking || view === "signals") && (
            <LegacySignals
              data={data}
              tracking={tracking}
              query={query}
              focus={signals.target.id}
            />
          )}
          {view === "accounts" && <TradingAccounts settings={() => account("connections")} />}
          {view === "activity" && (
            <Activity
              key={signals.target.revision}
              data={data}
              select={details}
              open={showServer}
            />
          )}
          {view === "notebook" && (
            <Notebook
              data={data}
              changeChats={(notebookChats) => write((prev) => ({ ...prev, notebookChats }))}
              selected={ref}
              newNote={() => saveNote("")}
              go={bookNavigate}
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
            const [type, ref, key] = url.split("/");
            if (type === "experiment") {
              const target = data.trials.find((x) => x.id === ref);
              if (target) {
                experiment(target);
                return;
              }
            }
            if (type === "job") {
              bookNavigate("job/" + ref);
              return;
            }
            if (type === "server") {
              showServer(ref, key);
              return;
            }
            go(url);
          }}
        />
      )}
      {modal === "event" && event && <EventDetail event={event} close={close} />}
      {modal === "delete" && note && (
        <ConfirmSheet
          title={tr("Delete this note?")}
          action={tr("Delete note")}
          confirm={() => void deleteNote(note)}
          close={close}
        />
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

function LegacySignals({
  data,
  tracking,
  query,
  focus,
}: {
  data: Studio;
  tracking: boolean;
  query: string;
  focus: string;
}) {
  const tr = useText();
  const records = (
    tracking
      ? data.signals.map((s) => ({
          id: s.id,
          title: s.symbol + " " + (s.direction === "rises" ? "↑" : "↓") + s.pct + "%",
        }))
      : data.jobs.map((j) => ({ id: j.id, title: j.title, detail: j.prompt }))
  ).filter((r) => r.title.toLowerCase().includes(query.trim().toLowerCase()));
  useEffect(() => {
    if (focus) document.getElementById("legacy-" + focus)?.scrollIntoView({ block: "center" });
  }, [focus]);
  if (!records.length) return null;
  return (
    <section className="stack">
      <h2>{tr("Browser archive · inactive", "浏览器存档 · 未运行")}</h2>
      {records.map((r) => (
        <div className="card padded" key={r.id} id={"legacy-" + r.id}>
          <b>{r.title}</b>
          {"detail" in r && <p>{String(r.detail)}</p>}
        </div>
      ))}
    </section>
  );
}
