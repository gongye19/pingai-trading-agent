"use client";
import { MarketExamples } from "../shared/market-examples";
import { WorkspaceLoading } from "./loading";
import { IdeaList } from "../experiments/ideas";

import { publishedStrategy } from "../../lib/strategies/strategy-board";

import { Activity, useCallback, useEffect, useState } from "react";
import { ArrowRight, Check, Sparkles } from "lucide-react";
import { useOps, useOperations, OpsContext } from "../operations/operations";
import { ApiError } from "../../lib/api/research";
import { bootstrap, type AccountData } from "../../lib/workspace/persist";
import { IdentityContext } from "../knowledge/memory";
import { marketOf, type Market, type Item, type Note } from "../../lib/local/demo";
import { type SettingsTab, type Preferences } from "../../lib/workspace/preferences";
import { usePreferences } from "./use-preferences";
import { Language, useText } from "../shared/language";
import { Notebook } from "../knowledge/notebook";
import { Account } from "./profile";
import { SideNav, nav } from "./navigation";
import { HomeOverview } from "../overview/home";
import { SignalBell } from "../signals/signal-bell";
import { monitorUnread } from "../../lib/signals/monitors";
import type { WorkEvent } from "../../lib/api/operations";
import { NotificationDetail } from "../signals/notification";
import { TradingAccounts } from "../accounts/accounts";
import { WatchList } from "../signals/monitors";
import { localEvent } from "../../lib/workspace/events";
import { useResearch } from "../chat/use-research";
import { reportIdeas, reportTrials } from "../../lib/chat/sessions";
import type { DraftTemplate } from "../chat/chat-composer";
import { Assistant } from "../chat/assistant";
import { StrategyBoard } from "../strategies/board";
import { Experiments } from "../experiments/experiments";
import { newTrial, trialTitle, type Trial, type Studio } from "../../lib/local/studio";
import { Finder } from "./panels";
import { useStudio } from "./use-studio";
import { useRoute } from "./use-route";
import { useChat } from "../chat/use-chat";
import { Topbar } from "./topbar";

import { ExperimentView } from "../experiments/experiment-view";
import { ConfirmSheet } from "./workspace-sheets";
import { useNoteActions, cancelTrial } from "./use-local-actions";
import { isExperimentRoute, routeView } from "../../lib/workspace/route-view";
import { useSignalsView } from "../signals/use-signals-view";

type Api = "ready" | "offline" | "unexpected";

export function Workspace({
  active,
  api,
  publicSite,
  researchOnly,
  failure,
}: {
  active: boolean;
  api: Api;
  publicSite: boolean;
  researchOnly: boolean;
  failure?: number;
}) {
  const [verified, setVerified] = useState<AccountData>();
  const [identity, setIdentity] = useState<AccountData | undefined>(
    api === "ready" || publicSite ? undefined : { enabled: false },
  );
  useEffect(() => {
    const changed = (e: StorageEvent) => {
      if (e.key === "pingai-account-change") location.reload();
    };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);
  const [unavailable, fail] = useState<number | undefined>(
    publicSite && api !== "ready" ? (failure ?? 503) : undefined,
  );
  useEffect(() => {
    if (active && api === "ready")
      void bootstrap(publicSite, setVerified)
        .then(setIdentity)
        .catch((e) => fail(e instanceof ApiError ? e.status : 503));
  }, [active, api, publicSite]);
  const operations = useOperations(active && !!verified?.enabled && !unavailable, verified?.id, researchOnly, publicSite);
  const { prefs, update, storageError } = usePreferences(identity, active);
  if (!active && !identity) return null;
  if (!identity)
    return (
      <main data-state={api} className="padded">
        {unavailable ? (
          <div className="stack" role="alert">
            <p>
              {unavailable === 403
                ? "Access denied · 访问被拒绝"
                : unavailable === 429
                  ? "Request limit reached · 已达请求限额"
                  : "Workspace unavailable · 工作区暂不可用"}
            </p>
            <button className="secondary" onClick={() => location.reload()}>
              Retry · 重试
            </button>
          </div>
        ) : (
          <WorkspaceLoading />
        )}
      </main>
    );
  return (
    <OpsContext.Provider value={operations}>
      <IdentityContext.Provider value={identity}>
        <Language.Provider value={prefs.language}>
          <WorkspaceView
            key={identity.id}
            active={active}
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
  active,
  identity,
  api,
  prefs,
  update,
  preferenceError,
}: {
  active: boolean;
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
  const { route, settings: requestedTab, setSettings } = useRoute(openSearch, closeMenu);
  const { data, write, loaded, storageError, syncError } = useStudio(identity);
  const ai = useResearch(active ? data.trials : [], write, active);
  const remote = useOps();
  // Derive a safe settings view without rewriting local deep links during bootstrap.
  const settings = remote.researchOnly && requestedTab === "connections" ? "profile" : requestedTab;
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
  const [event, setEvent] = useState<WorkEvent>();
  const [inbox, showInbox] = useState(false);
  const [note, setNote] = useState<Note>();
  const [notice, notify] = useState("");
  useEffect(() => {
    open("");
    showInbox(false);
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
  const page = isExperimentRoute(route)
    ? "experiments"
    : route.startsWith("notebook/")
      ? "notebook"
      : route;
  const currentPage = nav.find(([k]) => k === page);
  const {
    ref,
    trial: selectedTrial,
    view,
    returnTo,
  } = routeView(route, data, undefined, currentPage?.[0]);
  // Composer text stays in this workspace only. Opening a template never persists or sends it.
  const [drafts] = useState(() => new Map<string, string>());
  const [template, setTemplate] = useState<DraftTemplate>();
  useEffect(() => {
    if (view !== "ai") setTemplate(undefined);
  }, [view]);
  function draft(key: DraftTemplate["key"], text: string) {
    setTemplate({ key, text });
    go("ai");
  }
  const close = () => open("");
  const signals = useSignalsView({ go, search, view, items: remote.items });
  const { focus: focusJob, showServer } = signals;
  const chat = useChat({
    data: template && view === "ai" ? { ...data, activeSession: undefined } : data,
    log,
    ai,
    view,
    go,
    choose,
  });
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
    if (to === "notifications") {
      showInbox(true);
      void remote.refresh();
      return;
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
    setTemplate(undefined);
    write((prev) => ({ ...prev, activeSession }));
    go("ai");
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
      go("signals");
    } else go(path);
  }
  const tracking = view === "tracking";
  const localOnly = remote.researchOnly && (view === "accounts" || tracking);
  function openNotification(e: WorkEvent) {
    if (e.kind === "experiment" && data.trials.some((t) => t.id === e.ref)) {
      go("experiment/" + e.ref);
      return;
    }
    const record = remote.items.find((item) => item.kind === e.kind && item.id === e.ref);
    if (
      record &&
      (record.kind === "strategy" ? publishedStrategy(record) : record.state !== "draft") &&
      e.detail.executionMode !== "simulation"
    ) {
      showServer(e.kind, e.ref, e.id);
      return;
    }
    setEvent(e);
    open("notification");
  }
  if (!loaded) return active && <main data-state={api}><WorkspaceLoading /></main>;
  const bell = (
    <SignalBell
      key={route + settings}
      open={inbox}
      toggle={showInbox}
      openRemote={openNotification}
    />
  );
  const shell = (
    <div
      className={"shell " + (settings ? "settings-view" : collapsed ? "collapsed" : "")}
      data-state={api}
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
        unread={monitorUnread(remote.items, remote.notifications)}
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
          view={localOnly ? "local-only" : view}
          title={tr(currentPage?.[1] ?? "Overview")}
          back={view === "experiment" ? returnTo : undefined}
          query={query}
          search={search}
          go={go}
          guide={(question) => draft("guide", question)}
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
              go={go}
              openServer={showServer}
              save={(update) => write((prev) => ({ ...prev, ...update(prev) }))}
              analyze={(symbol, text) => draft(`news-${symbol}`, text)}
              ask={(q) => chat.ask(q, { entry: "workspace" })}
            />
          )}
          {view === "strategies" && (
            <StrategyBoard
              query={query}
              key={signals.target.revision}
              focus={signals.target.id}
              trials={data.trials}
              go={go}
            />
          )}
          {(view === "ideas" || view === "experiments") && (
            <section className="experiment-library">
              <header>
                <div className="view-tabs" role="group" aria-label={tr("Experiments")}>
                  <button type="button" aria-pressed={view === "ideas"} onClick={() => go("ideas")}>
                    {tr("Ideas")}
                  </button>
                  <button
                    type="button"
                    aria-pressed={view === "experiments"}
                    onClick={() => go("experiments")}
                  >
                    {tr("Strategy backtests")}
                  </button>
                </div>
                <button
                  type="button"
                  className="secondary analyze-history"
                  onClick={() =>
                    draft(
                      "experiment",
                      tr(
                        "Analyze my existing experiments and suggest new strategies or ideas worth testing.",
                        "帮我分析已有实验，挖掘可能的新策略或值得进一步验证的想法。",
                      ),
                    )
                  }
                >
                  <Sparkles size={15} />
                  {tr("Analyze experiments with AI", "用 AI 分析已有实验")}
                </button>
              </header>
              {view === "ideas" ? (
                <IdeaList key={signals.target.revision} focus={signals.target.id} query={query} />
              ) : remote.researchOnly && remote.enabled && !remote.offline && !remote.loading && !data.trials.length ? (
                <MarketExamples kind="backtests" query={query} />
              ) : (
                <Experiments data={data} query={query} open={experiment} />
              )}
            </section>
          )}
          {view === "experiment" && (
            <ExperimentView trial={selectedTrial} data={data} stop={stopRun} openChat={choose} />
          )}
          {view === "missing" && (
            <p className="empty">{tr("Strategy unavailable", "找不到这个策略")}</p>
          )}
          {view === "ai" && (
            <Assistant
              drafts={drafts}
              template={template}
              openServer={showServer}
              model={ai.model}
              decide={(i, approval, approve) => {
                if (!remote.researchOnly && session)
                  void ai.decide(session.id, i, approval, approve);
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
              edit={(target, patch) => {
                if (!patch) drafts.delete("session-" + target.id);
                chat.editSession(target, patch);
              }}
              send={(q, prior) => {
                const sent = chat.ask(q, undefined, prior);
                if (sent) setTemplate(undefined);
                return sent;
              }}
              stop={(turn) => {
                if (session) void ai.stop(session.id, turn);
              }}
              notes={data.notes}
              note={saveNote}
            />
          )}
          {localOnly && (
            <p className="empty" role="status">
              {remote.loading
                ? tr("Loading…", "加载中…")
                : tr(
                    "Account and trading features are available locally only.",
                    "账户与交易功能仅在本机开放。",
                  )}
            </p>
          )}
          {(view === "signals" || (tracking && !localOnly)) && (
            <WatchList
              key={view + signals.target.revision}
              tracking={tracking}
              clearSearch={() => search("")}
              query={query}
              ask={() => choose()}
              data={data}
              focus={signals.target.id}
              eventId={signals.target.eventId}
            />
          )}
          {view === "accounts" && !localOnly && (
            <TradingAccounts settings={() => account("connections")} />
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
      {modal === "notification" &&
        event &&
        (!remote.researchOnly || remote.notifications.some((e) => e.id === event.id)) && (
          <NotificationDetail event={event} close={close} open={showServer} />
        )}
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
  // Pause page effects while retaining form edits. Session sync and in-flight
  // replies stay above this boundary so a visit home never cancels a request.
  return <Activity mode={active ? "visible" : "hidden"}>{shell}</Activity>;
}
