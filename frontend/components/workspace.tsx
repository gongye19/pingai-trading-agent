"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Check } from "lucide-react";
import { useOps, useOperations, OpsContext, IdeaList } from "./operations";
import { bootstrap, type AccountData } from "../lib/persist";
import { IdentityContext } from "./memory";
import { markets, marketOf, type Market, type Asset, type Item, type Note } from "../lib/demo";
import { followed, type SettingsTab, type Preferences } from "../lib/preferences";
import { usePreferences } from "./use-preferences";
import { Language, useText } from "./language";
import { Notebook } from "./notebook";
import { Account } from "./profile";
import { SideNav, nav } from "./navigation";
import { HomeOverview } from "./home";
import { SignalBell } from "./signal-bell";
import {
  appendDeliveries,
  browserDeliveries,
  markSignalsRead,
  signalTarget,
  localPreviews,
} from "../lib/signal-inbox";
import { TradingAccounts } from "./accounts";
import { WatchList } from "./watch-list";
import { Activity } from "./activity";
import { localEvent } from "../lib/events";
import { PublishPaper, RunCard } from "./run-tools";
import { useResearch } from "./use-research";
import { reportIdeas } from "../lib/sessions";
import { Assistant } from "./assistant";
import { StrategyBoard, LiveDetail } from "./board";
import { Experiments, propose } from "./experiments";
import { Signals, JobEditor } from "./research";
import { newTrial, trialTitle, type Trial, type Studio } from "../lib/studio";
import { Confirm, EventDetail, Finder, SignalEditor } from "./panels";
import { useStudio } from "./use-studio";
import { useRoute } from "./use-route";
import { useChat } from "./use-chat";
import { Topbar } from "./topbar";
import { StrategyDetail } from "./strategy-detail";
import { ExperimentView } from "./experiment-view";
import { AssetSheet, ConfirmSheet, NoteSheet, WatchSheet } from "./workspace-sheets";
import { useNoteActions, useTrialActions } from "./use-local-actions";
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
  const operations = useOperations(!!identity?.enabled);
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
  const { route, setRoute, settings, setSettings } = useRoute(openSearch, closeMenu);
  const { data, write, loaded, asOf, storageError, syncError } = useStudio(identity);
  const ai = useResearch(data.trials, write);
  const remote = useOps();
  useEffect(() => {
    write((prev) => {
      const sessions = prev.sessions && reportIdeas(prev.sessions, remote.items, tr);
      return sessions ? { ...prev, sessions } : prev;
    });
    // tr changes identity each render; the language only affects the copy.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [remote.items, write]);
  const selected = followed(prefs.interest);
  const [publishing, preparePaper] = useState<{ trial: Trial; text?: string }>();
  const [trial, setTrial] = useState<Trial>(() => newTrial("", true));
  const [asset, select] = useState<Asset>("NVDA");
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
    current,
    deployment,
    trial: selectedTrial,
    view,
    returnTo,
  } = routeView(route, data, trial, currentPage?.[0]);
  const orders = data.paperOrders ?? [];
  const source = data.trials.find((t) => t.id === current?.trialId);
  const [experimentTab, setExperimentTab] = useState<"ideas" | "strategies">("ideas");
  const market = current ? marketOf(current.symbol) : selected[0];
  const close = () => open("");
  const signals = useSignalsView({
    save,
    go,
    open,
    search,
    view,
    initial: markets[market].initial,
  });
  const { focus: focusJob, startJob } = signals;
  function showServer(kind: string, ref: string) {
    if (kind === "idea" || kind === "experiment")
      setExperimentTab(kind === "idea" ? "ideas" : "strategies");
    signals.showServer(kind, ref);
  }
  const chat = useChat({ data, log, ai, view, go, choose });
  const { session, sessions, linkedTrials } = chat;
  const { startRun, stopRun, recordTrial, publishPaper, previewFill } = useTrialActions({
    data,
    write,
    save,
    go,
    view,
    notify,
    route,
    setRoute,
    published: () => preparePaper(undefined),
  });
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
    if (to.startsWith("strategy/")) {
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
    const entry = localEvent({ title, detail, area, kind: "update", actor });
    write((prev) => ({ ...prev, ...values, events: [entry, ...prev.events] }));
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

  // Experiments and paper strategies.
  function experiment(t: Trial) {
    if (t.state === "Completed")
      log(tr("Experiment opened", "查看实验结果"), trialTitle(t), "Experiments");
    if (!t.id) setTrial(t);
    go("experiment/" + (t.id || "new"));
  }
  function explore(q = "") {
    experiment(propose(q, market));
  }

  // Notebook, watchlist and navigation helpers.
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
  function showItem(a: Asset) {
    log(tr("Price details opened", "查看行情详情"), a, "Watchlist");
    select(a);
    open("asset");
  }
  function toggleWatch(s: Asset, remove: boolean) {
    log(
      remove ? tr("Removed from watchlist", "已移出自选") : tr("Added to watchlist", "已加入自选"),
      s,
      "Watchlist",
      "user",
      { watch: remove ? data.watch.filter((a) => a !== s) : [...data.watch, s] },
    );
  }

  const tracking = view === "tracking";
  const previews =
    view === "signals" || tracking ? localPreviews(data, signals.target.id) : undefined;
  const unreadSignals = browserDeliveries(data.events).filter((e) => !e.seen);
  const bell = loaded && (
    <SignalBell
      key={route + settings}
      data={data}
      openRemote={(e) => {
        if (e.kind === "experiment" && data.trials.some((t) => t.id === e.ref))
          go("experiment/" + e.ref);
        else if (remote.items.some((i) => i.id === e.ref && i.state !== "draft"))
          showServer(e.kind, e.ref);
        else {
          focusJob("");
          go("activity");
          setTimeout(() => document.getElementById("event-" + e.id)?.focus(), 150);
        }
      }}
      asOf={asOf}
      arrive={(entries) =>
        write((prev) => {
          const events = appendDeliveries(prev.events, entries);
          return events === prev.events ? prev : { ...prev, events };
        })
      }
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
          back={current || deployment || view === "experiment" ? returnTo : undefined}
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
          {view === "overview" && (
            <HomeOverview
              data={data}
              selected={selected}
              interest={prefs.interest}
              asOf={asOf}
              log={log}
              showAsset={showItem}
              editWatch={() => open("watch")}
              ask={chat.ask}
              go={go}
              openServer={showServer}
              showSignal={(ref) => bookNavigate("job/" + ref)}
              readFeed={(key) =>
                write((prev) => ({ ...prev, events: markSignalsRead(prev.events, "feed:" + key) }))
              }
            />
          )}
          {view === "strategies" && (
            <StrategyBoard
              query={query}
              key={signals.target.revision}
              data={data}
              go={go}
              commit={save}
            />
          )}
          {view === "experiments" && (
            <>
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
                    {key === "ideas"
                      ? tr("Ideas", "想法实验")
                      : tr("Strategy experiments", "策略实验")}
                    <span>
                      {key === "ideas"
                        ? remote.items.filter((i) => i.kind === "idea").length
                        : data.trials.length}
                    </span>
                  </button>
                ))}
              </div>
              {experimentTab === "ideas" ? (
                <IdeaList query={query} />
              ) : (
                <Experiments data={data} query={query} open={experiment} />
              )}
            </>
          )}
          {view === "experiment" && loaded && (
            <ExperimentView
              trial={selectedTrial}
              route={route}
              data={data}
              stop={stopRun}
              start={startRun}
              openChat={choose}
              record={recordTrial}
              publish={(trial) => preparePaper({ trial })}
              go={bookNavigate}
            />
          )}
          {view === "missing" && loaded && (
            <p className="empty">{tr("Strategy unavailable", "找不到这个策略")}</p>
          )}
          {deployment && <LiveDetail deployment={deployment} go={go} />}
          {current && (
            <StrategyDetail
              strategy={current}
              source={source}
              paperFill={orders.find((o) => o.strategy === current.id)}
              data={data}
              asOf={asOf}
              market={market}
              go={go}
              experiment={experiment}
              toggle={() => open("confirm")}
              previewFill={previewFill}
              select={details}
            />
          )}
          {view === "ai" && (
            <Assistant
              model={ai.model}
              decide={(i, approval, approve) => {
                if (session) void ai.decide(session.id, i, approval, approve);
              }}
              go={go}
              taskUpdate={linkedTrials.map((t) => t.id + t.state).join(",") + data.jobs.length}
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
                    {linkedTrials.map((t) => (
                      <RunCard
                        key={t.id}
                        trial={t}
                        stop={() => stopRun(t)}
                        go={go}
                        paper={data.strategies.find((s) => s.trialId === t.id)}
                        publish={() => preparePaper({ trial: t })}
                      />
                    ))}
                  </>
                )
              }
              openNote={(id) => go("notebook/" + id)}
              running={new Set(running.flatMap((t) => (t.sessionId ? [t.sessionId] : [])))}
              session={session}
              sessions={sessions}
              choose={choose}
              edit={chat.editSession}
              send={chat.ask}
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
          {previews && (tracking ? previews.signals : previews.jobs).length > 0 && (
            <section className="local-preview">
              <h2>{tr("Browser previews · Sample data", "浏览器预览 · 示例数据")}</h2>
              <Signals
                query={query}
                tab={tracking ? "alerts" : "tasks"}
                go={bookNavigate}
                key={
                  signals.target.revision +
                  "-" +
                  signals.target.id +
                  "-" +
                  data.jobs.find((j) => j.id === signals.target.id)?.version
                }
                focus={settings ? "" : signals.target.id}
                focusRun={signals.target.run}
                market={market}
                data={{ ...data, ...previews }}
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
              />
            </section>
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
      {publishing && (
        <PublishPaper
          {...publishing}
          data={data}
          close={() => preparePaper(undefined)}
          publish={publishPaper}
        />
      )}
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
      {modal === "job" && signals.job && (
        <JobEditor
          initial={signals.job}
          stock={market === "stocks"}
          close={close}
          save={signals.saveJob}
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
        <SignalEditor initial={signals.draft} close={close} save={signals.createAlert} />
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
        <AssetSheet
          asset={asset}
          close={close}
          track={() => signals.newAlert(asset)}
          explore={explore}
        />
      )}
      {modal === "watch" && (
        <WatchSheet
          watch={data.watch}
          markets={view === "overview" ? selected : undefined}
          toggle={toggleWatch}
          close={close}
        />
      )}
      {modal === "note" && <NoteSheet close={close} save={saveNote} />}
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
