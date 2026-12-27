"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Check } from "lucide-react";
import { useOps, useOperations, OpsContext, Audit, ServerSignals, Tracking, IdeaList } from "./operations";
import { bootstrap, type AccountData } from "../lib/persist";
import { IdentityContext } from "./memory";
import {
  markets,
  marketOf,
  type Market,
  id,
  type Asset,
  type Item,
  type Note,
} from "../lib/demo";
import { followed, type SettingsTab, type Preferences } from "../lib/preferences";
import { usePreferences } from "./use-preferences";
import { Language, useText } from "./language";
import { Notebook } from "./notebook";
import { Account } from "./profile";
import { SideNav, nav } from "./navigation";
import { HomeOverview } from "./home";
import { SignalBell } from "./signal-bell";
import { appendDeliveries, markSignalsRead, signalTarget } from "../lib/signal-inbox";
import { localAccount } from "../lib/accounts";
import { TradingAccounts } from "./accounts";
import { Activity } from "./activity";
import { Operator } from "./operator";
import { localEvent } from "../lib/events";
import { ClarifyRun, PublishPaper, RunCard } from "./run-tools";
import { useResearch } from "./use-research";
import { reportIdeas } from "../lib/sessions";
import { Assistant } from "./assistant";
import { StrategyBoard, LiveDetail } from "./board";
import { Experiments, propose } from "./experiments";
import { Signals, JobEditor, jobFrom } from "./research";
import { newTrial, trialTitle, type Trial, type Studio } from "../lib/studio";
import { Confirm, EventDetail, Finder, SignalEditor } from "./panels";
import { useStudio } from "./use-studio";
import { useRoute } from "./use-route";
import { useChat } from "./use-chat";
import { Topbar } from "./topbar";
import { StrategyDetail } from "./strategy-detail";
import { ExperimentView } from "./experiment-view";
import { AssetSheet, ConfirmSheet, NoteSheet, WatchSheet } from "./workspace-sheets";
import { useNoteActions, useReset, useTrialActions } from "./use-local-actions";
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
  const { data, write, example, loaded, asOf, storageError, syncError } = useStudio(identity);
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
  const [clarifying, clarifyTrial] = useState<Trial>();
  const [publishing, preparePaper] = useState<{ trial: Trial; text?: string }>();
  const [trial, setTrial] = useState<Trial>(() => newTrial("", true));
  const [asset, select] = useState<Asset>("NVDA");
  const [event, setEvent] = useState<Item>();
  const fromOperator = useRef(false);
  const [resetId, resetOperator] = useState(0);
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
  const inStudio = view === "strategies" || view === "experiments";
  const market = current ? marketOf(current.symbol) : selected[0];
  const close = () => open("");
  const signals = useSignalsView({
    data,
    save,
    go,
    open,
    search,
    view,
    initial: markets[market].initial,
  });
  const { focus: focusJob, startJob, showServer } = signals;
  const chat = useChat({
    data,
    write,
    log,
    enabled: !!identity.enabled,
    ai,
    view,
    market,
    go,
    choose,
    openMemory: () => account("memory"),
    startJob,
    clarify: clarifyTrial,
    publish: preparePaper,
  });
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
    started: () => clarifyTrial(undefined),
    published: () => preparePaper(undefined),
  });
  const { saveNote, updateNote, deleteNote } = useNoteActions({ write, save, go, view, notify });
  const resetDemo = useReset({
    data,
    write,
    go,
    notify,
    example,
    keepServer: !!identity.enabled,
    done: () => resetOperator((x) => x + 1),
  });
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
    if (to.startsWith("strategy/") && !fromOperator.current) {
      const strategy = data.strategies.find((s) => s.id === to.slice(9));
      if (strategy) log(tr("Strategy opened", "查看策略"), strategy.name, "Strategies");
    }
    const next = "#" + to;
    if (location.hash !== next) location.hash = next;
    else window.scrollTo(0, 0);
  }
  // Operator-driven user actions change data without adding a user event of their own.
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
    // Read the ref now. React may run the updater after the operator action returns.
    const quiet = fromOperator.current;
    write((prev) => {
      const patch = typeof values === "function" ? values(prev) : values;
      if (quiet) return { ...prev, ...patch };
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
    if (t.state === "Completed" && !fromOperator.current)
      log(tr("Experiment opened", "查看实验结果"), trialTitle(t), "Experiments");
    if (!t.id) setTrial(t);
    go("experiment/" + (t.id || "new"));
  }
  function explore(q = "") {
    experiment(propose(q, market));
  }

  // Notebook, watchlist and navigation helpers.
  function handoff(action: "chat" | "experiment" | "signal", text: string, n: Note) {
    if (action === "chat") chat.ask(text, { entry: "notebook", note: n.id, excerpt: text });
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

  const linkedId = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const linkedNote = data.notes.find((n) => n.id === linkedId);
  const unreadSignals = data.events.filter((e) => !e.seen && e.id.startsWith("feed:"));
  const bell = loaded && (
    <SignalBell
      key={route + settings}
      data={data}
      openRemote={(e) => showServer(e.kind, e.ref)}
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
        go("signals");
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
        settings={settings}
        back={back}
        route={route}
        go={go}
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
          api={api}
          reset={() => open("reset")}
          value={prefs}
          save={savePreferences}
          storageError={preferenceError}
        />
      )}
      <main hidden={!!settings} inert={mobile || !!settings} data-view={view}>
        <Topbar
          view={view}
          title={inStudio ? tr("Strategies") : tr(currentPage?.[1] ?? "Overview")}
          back={current || deployment || view === "experiment" ? returnTo : undefined}
          signalTab={signals.tab}
          changeTab={signals.changeTab}
          query={query}
          search={search}
          go={go}
          toggleSidebar={() => collapse(!collapsed)}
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
              showSignal={(ref) => {
                focusJob(ref);
                go("signals");
              }}
              readFeed={(key) =>
                write((prev) => ({ ...prev, events: markSignalsRead(prev.events, "feed:" + key) }))
              }
            />
          )}
          {view === "strategies" && (
            <StrategyBoard
              query={query}
              publish={(trial) => preparePaper({ trial })}
              data={data}
              go={go}
              commit={save}
            />
          )}
          {view === "experiments" && <IdeaList />}
          {view === "experiments" && <Experiments data={data} query={query} open={experiment} />}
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
              resolveMemory={chat.resolveMemory}
              model={ai.model}
              confirmPlan={(p, q) => {
                if (session) ai.confirm(p, session.id, q);
              }}
              decide={(i, approval, approve) => {
                if (session) void ai.decide(session.id, i, approval, approve);
              }}
              used={new Set(linkedTrials.map((t) => t.id))}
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
              explore={(q) => {
                if (linkedNote) return handoff("experiment", q, linkedNote);
                const draft = {
                  ...chat.draftFromChat(q, session?.turns.slice(0, -1) ?? []),
                  sessionId: session?.id,
                };
                if (draft.rule) clarifyTrial(draft);
                else experiment(draft);
              }}
              signal={(q) =>
                linkedNote
                  ? handoff("signal", q, linkedNote)
                  : startJob({ ...jobFrom(q), sessionId: session?.id })
              }
            />
          )}
          {view === "signals" && <ServerSignals tab={signals.tab} query={query} />}
          {view === "tracking" && <Tracking query={query} />}
          {view === "signals" && (
            <details className="sample-signals" open={!remote.enabled}>
              <summary>{tr("Local examples and browser drafts", "本地示例与浏览器草稿")}</summary>
              <Signals
                query={query}
                tab={signals.tab}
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
              />
            </details>
          )}
          {view === "accounts" && (
            <TradingAccounts
              local={localAccount(data.strategies, orders)}
              go={go}
              configured={!!prefs.connections?.address}
              settings={() => account("connections")}
            />
          )}
          {view === "activity" && <Audit />}
          {view === "activity" && <Activity data={data} select={details} />}
          {view === "notebook" && (
            <Notebook
              data={data}
              changeChats={(notebookChats) => write((prev) => ({ ...prev, notebookChats }))}
              selected={ref}
              newNote={() => {
                if (fromOperator.current) open("note");
                else saveNote("");
              }}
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
      {clarifying && (
        <ClarifyRun initial={clarifying} close={() => clarifyTrial(undefined)} start={startRun} />
      )}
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
              focusJob(ref);
              go("signals");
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
        <AssetSheet asset={asset} close={close} track={() => signals.newAlert(asset)} explore={explore} />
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
      {modal === "reset" && (
        <ConfirmSheet
          title={tr("Reset demo data?")}
          body={tr(
            "Reset saved demo records for both markets, including notes and experiments? Your profile preferences will stay unchanged.",
          )}
          action={tr("Reset demo")}
          confirm={() => void resetDemo()}
          close={close}
        />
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
