"use client";

import { useOps, useOperations, OpsContext, Audit, ForwardForm, ServerSignals } from "./operations";
import { bootstrap, syncSessions, type AccountData } from "../lib/persist";
import { serverItems, tabKind, triggers, type SignalTab } from "../lib/operations";
import { IdentityContext } from "./memory";
import {
  useCallback,
  useEffect,
  useState,
  useRef,
  type Dispatch,
  type SetStateAction,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Columns3,
  Bell,
  ListChecks,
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
  isStock,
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
import { ListTools } from "./studio-ui";
import { Coin } from "./art";
import { stockExample } from "../lib/stocks";
import {
  combine,
  defaults,
  followed,
  preferences,
  preferenceKey,
  settingsTab,
  type SettingsTab,
  workspaceKey,
  type Preferences,
} from "../lib/preferences";
import { Language, useText } from "./language";
import { Notebook } from "./notebook";
import { approvedContext, attachment, forgetSource, removeNote } from "../lib/notebook";
import { Account } from "./profile";
import { SideNav, nav } from "./navigation";
import { Performance, Replay } from "./performance";
import { Heading, Events, Strategies, Status } from "./overview";
import { MarketUpdates } from "./home";
import { Watchlist } from "./watchlist";
import { SignalBell } from "./signal-bell";
import { appendDeliveries, markSignalsRead, signalTarget } from "../lib/signal-inbox";
import { SignalFeed } from "./signal-feed";
import { demoFill, localAccount } from "../lib/accounts";
import { TradingAccounts } from "./accounts";
import { Activity } from "./activity";
import { workspacePage } from "../lib/commands";
import { Operator } from "./operator";
import { appendTurn, sessionFacts, type Session, type Scope } from "../lib/sessions";
import { capEvents, localEvent, migrateEvents } from "../lib/events";
import { localPart, serverPart, withServer } from "../lib/ownership";

import { ClarifyRun, PublishPaper, RunCard, Progress } from "./run-tools";
import { latestFigures } from "../lib/report-facts";
import { ResearchPlan } from "./research-plan";
import { useResearch } from "./use-research";
import { research } from "../lib/research";
import { Assistant } from "./assistant";
import { respond, scopeName } from "../lib/chat";
import { restoreDrafts } from "../lib/board";
import { StrategyBoard, LiveDetail } from "./board";
import { ExperimentPage, Experiments, TrialReport, propose } from "./experiments";
import { Signals, JobEditor, jobFrom } from "./research";
import {
  changeRun,
  canPublish,
  settle,
  duration,
  refine,
  prepare,
  describe,
  newTrial,
  trialTitle,
  type Trial,
  type Job,
  type Paper,
  type Studio,
} from "../lib/studio";
import { Confirm, EventDetail, Finder, Sheet, SignalEditor } from "./panels";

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
  const prefKey = identity?.id ? preferenceKey + ":" + identity.id : preferenceKey;
  const [prefs, setPrefs] = useState<Preferences>(defaults);
  const [storageError, storageFail] = useState(false);
  useEffect(() => {
    try {
      if (identity)
        setPrefs(
          preferences(
            JSON.parse(
              localStorage.getItem(prefKey) ??
                (identity.legacy ? localStorage.getItem(preferenceKey) : null) ??
                "null",
            ),
          ),
        );
    } catch {
      storageFail(true);
    }
  }, [identity, prefKey]);
  useEffect(() => {
    document.documentElement.lang = prefs.language;
    document.title =
      prefs.language === "zh-CN" ? "PingAI · 投资工作区" : "PingAI · Investment workspace";
  }, [prefs.language]);
  function update(next: Preferences) {
    setPrefs(next);
    try {
      localStorage.setItem(prefKey, JSON.stringify(next));
      storageFail(false);
      return true;
    } catch {
      storageFail(true);
      return false;
    }
  }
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
  const [route, setRoute] = useState("overview");
  const [settings, setSettings] = useState<SettingsTab>();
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
  const selected = followed(prefs.interest);
  const [seeds] = useState(() => ({
    stocks: prepare(stockExample, "stocks"),
    crypto: prepare(cryptoExample, "crypto"),
  }));
  const [example] = useState(() => combine(seeds.stocks, seeds.crypto));
  const [data, setData] = useState<Studio>(example);
  // Every writer passes through here, so the local event list stays bounded.
  const write: Dispatch<SetStateAction<Studio>> = useCallback(
    (next) => setData((prev) => capEvents(typeof next === "function" ? next(prev) : next)),
    [],
  );
  const [syncError, setSyncError] = useState(false);
  const storageKey = identity.id ? workspaceKey + ":" + identity.id : workspaceKey;
  const [loaded, load] = useState(false);
  const [asOf, setTime] = useState(Date.UTC(2026, 11, 25));

  const [clarifying, clarifyTrial] = useState<Trial>();
  const [publishing, preparePaper] = useState<{ trial: Trial; text?: string }>();
  const [modal, open] = useState("");
  const [collapsed, collapse] = useState(false);
  const [mobile, menu] = useState(false);
  const [trial, setTrial] = useState<Trial>(() => newTrial("", true));
  const [job, setJob] = useState<Job>();
  const [signalTab, switchSignals] = useState<SignalTab>("tasks");
  const [jobTarget, setJobTarget] = useState<{ id: string; run?: number; revision: number }>({
    id: "",
    revision: 0,
  });
  const chosenJob = jobTarget.id;
  function focusJob(id: string, run?: number) {
    switchSignals(data.signals.some((s) => s.id === id) ? "alerts" : "tasks");
    search("");
    setJobTarget((prev) => ({ id, run, revision: prev.revision + 1 }));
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
      let initial: Studio & { read?: boolean };
      try {
        const saved =
          localStorage.getItem(storageKey) ??
          (identity.legacy ? localStorage.getItem(workspaceKey) : null);
        function legacy(m: Market) {
          const raw = identity.id && !identity.legacy ? null : localStorage.getItem(markets[m].storage);
          return raw ? { ...seeds[m], ...JSON.parse(raw) } : seeds[m];
        }
        initial = saved ? JSON.parse(saved) : combine(legacy("stocks"), legacy("crypto"));
      } catch {
        storageFail(true);
        initial = { ...example };
      }
      const { read, ...stored } = initial;
      // A new account keeps this browser's earlier chats until its first sync.
      const merged = identity.history?.version ? withServer(stored, identity.history) : stored;
      write({
        ...merged,
        sessions: merged.sessions?.map((s) => ({
          ...s,
          turns: s.turns.map((t) =>
            t.pending
              ? {
                  ...t,
                  pending: undefined,
                  error: true,
                  answer: "Request interrupted. Please try again.",
                }
              : t,
          ),
        })),
        deployments: restoreDrafts(merged.deployments),
        events: migrateEvents(merged.events, read),
      });
    } catch {
      storageFail(true);
    }
    const sync = () => {
      const path = parseRoute(location.hash);
      const tab = settingsTab(path);
      setSettings(tab);
      if (!tab) setRoute(path);
      else if (typeof history.state?.settingsFrom === "string") setRoute(history.state.settingsFrom);
    };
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
        e.key === "/" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        !document.querySelector("dialog[open],.settings-page") &&
        !(e.target as HTMLElement).closest("input,textarea,select,[contenteditable]")
      ) {
        const input = document.querySelector<HTMLInputElement>(".lab-search input");
        if (input) {
          e.preventDefault();
          input.focus();
        }
      }
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "k" &&
        !document.querySelector("dialog[open], .settings-page")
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
  }, [seeds, storageKey, identity, example]);
  useEffect(() => {
    open("");
    menu(false);
    window.scrollTo(0, 0);
  }, [route, settings]);
  useEffect(() => {
    if (loaded && identity.enabled) syncSessions(data, setSyncError);
    if (loaded && !storageError)
      try {
        localStorage.setItem(
          storageKey,
          JSON.stringify(identity.enabled ? localPart(data) : data),
        );
      } catch {
        storageFail(true);
      }
  }, [data, loaded, storageError, identity, storageKey]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(t);
  }, [notice]);
  useEffect(() => search(""), [route]);
  const running = data.trials.filter((t) => t.state === "Running");
  const ai = useResearch(data.trials, write);
  const due = Math.min(...running.filter((t) => !t.remote).map((t) => (t.started ?? 0) + duration));
  useEffect(() => {
    if (!loaded || !Number.isFinite(due)) return;
    const timer = setTimeout(
      () => {
        const at = Date.now(),
          stamp = now();
        write((prev) => settle(prev, at, stamp));
      },
      Math.max(0, due - Date.now()) + 10,
    );
    return () => clearTimeout(timer);
  }, [due, loaded]);
  const linkedTrials = session ? data.trials.filter((t) => t.sessionId === session.id) : [];
  function startRun(t: Trial) {
    if (!t.rule) return;
    const next: Trial = {
      ...t,
      id: t.id && t.state === "Draft" ? t.id : id(),
      state: "Running",
      started: Date.now(),
      date: now(),
      result: undefined,
      recent: undefined,
    };
    write((prev) => changeRun(prev, next, next.date));
    clarifyTrial(undefined);
    if (view !== "ai") go("experiment/" + next.id);
  }
  function stopRun(t: Trial) {
    if (t.remote) {
      void research("runs/" + t.id, "DELETE").catch(() =>
        notify(tr("Could not cancel. Try again.", "取消失败，请重试。")),
      );
      return;
    }
    const stamp = now();
    write((prev) => changeRun(prev, { ...t, state: "Cancelled", date: stamp }, stamp));
  }
  function publishPaper(s: Paper) {
    if (data.strategies.some((p) => p.trialId === s.trialId)) return;
    save(
      { strategies: [s, ...data.strategies] },
      "update",
      "Paper strategy published",
      s.name + " · " + money(s.capital!) + " · " + money(s.amount),
      s.id,
    );
    preparePaper(undefined);
    if (view !== "ai") go("strategies");
  }
  const current = data.strategies.find((s) => "strategy/" + s.id === route);
  const orders = data.paperOrders ?? [];
  const paperFill = orders.find((o) => o.strategy === current?.id);
  function previewFill(s: Paper) {
    if (
      !s.active ||
      s.archived ||
      !s.trialId ||
      s.amount > (s.capital ?? 0) ||
      orders.some((o) => o.strategy === s.id)
    )
      return;
    const time = new Intl.DateTimeFormat("en-US", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      timeZone: "Asia/Hong_Kong",
    })
      .format(new Date())
      .replace(",", "");
    const order = demoFill(s, assets[s.symbol].price, time);
    save(
      {
        paperOrders: [order, ...orders],
        strategies: data.strategies.map((p) => (p.id === s.id ? { ...p, pnl: 0 } : p)),
      },
      "trade",
      tr("Sample fill recorded", "已记录示例成交"),
      order.id + " · " + money(s.amount),
      s.id,
    );
  }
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
        : section === "strategy" || section === "deployment"
          ? "missing"
          : route === "experiments"
          ? "experiments"
          : (currentPage?.[0] ?? "overview");
  const inStudio = view === "strategies" || view === "experiments";
  const returnTo =
    section === "experiment" && !["board", "publish"].includes(action) ? "experiments" : "strategies";
  const home = homeData({ ...data, strategies: data.strategies.filter((s) => !s.archived) }, selected);
  const onHome = view === "overview";
  const market = current ? marketOf(current.symbol) : selected[0];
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
    const entry = localEvent({ title, detail, area, kind: "update", actor });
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
    const persisted = update(next);
    if (settings && persisted) notify(tr("Changes saved", "已保存更改"));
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
    if (identity.enabled && base.scope.entry === "workspace") {
      const match = question.match(
        /^(?:请|帮我)?(?:记住|请记住|记一下|remember(?: that)?)\s*[：:,，]?\s*(.{1,600})$/i,
      );
      if (
        /^(?:请|帮我)?(?:忘掉|忘记|删除记忆|修改记忆|管理记忆|查看记忆|列出记忆|forget |list memories|manage memor|edit memor|delete memor)/i.test(
          question,
        )
      ) {
        account("memory");
        return;
      }
      if (match && !/[?？]$/.test(question)) {
        const next = appendTurn(base, {
          question,
          answer: tr(
            "Review this memory before saving it for future chats.",
            "请确认这条记忆，保存后可用于后续对话。",
          ),
          evidence: tr("Pending confirmation", "待你确认"),
          suggestion: { id: crypto.randomUUID(), kind: "preference", body: match[1] },
        });
        write((prev) => ({
          ...prev,
          sessions: [next, ...(prev.sessions ?? []).filter((s) => s.id !== base.id)],
          activeSession: base.id,
        }));
        return;
      }
    }
    const destination = base.scope.entry === "workspace" ? workspacePage(question) : undefined;
    const useTools = identity.enabled && !!ai.model;
    const tracking =
      !useTools &&
      base.scope.entry === "workspace" &&
      /帮我.{0,8}(关注|跟踪|监控)|每天.{0,10}(整理|收集|搜集|关注)|^(?:please )?(?:track|monitor|watch) /i.test(
        question,
      ) &&
      !/不要|别|取消|停止|不再|买入|卖出|回测|停止|暂停|don't|stop|cancel/i.test(question);
    if (tracking) startJob({ ...jobFrom(question), sessionId: base.id });
    const wantsPaper =
      !useTools &&
      base.scope.entry === "workspace" &&
      /发布.{0,12}模拟|上模拟盘|publish.{0,12}paper/i.test(question) &&
      !/不要|取消|别|don't|do not|实盘|live/i.test(question);
    const requestRun =
      base.scope.entry === "workspace" &&
      !tracking &&
      !wantsPaper &&
      /回测|测试一下|跑实验|backtest/i.test(question) &&
      !/不买|别买|不要|取消|停止|暂停|don't|cancel/i.test(question);
    if (
      base.scope.entry === "workspace" &&
      !destination &&
      !tracking &&
      !wantsPaper &&
      ai.model
    ) {
      if (base.turns.some((t) => t.pending)) return;
      const figures = latestFigures(question, linkedTrials);
      if (figures) {
        const next = appendTurn(base, figures);
        log(tr("Backtest results", "回测结果"), figures.evidence, "AI Workspace", "system", {
          sessions: [next, ...sessions.filter((s) => s.id !== base.id)],
          activeSession: next.id,
        });
        return;
      }
      const turn = {
        question,
        model: ai.model,
        pending: id(),
        answer: tr("Thinking…", "正在分析…"),
        evidence: ai.model,
      };
      const next = appendTurn(base, turn);
      log(tr("Question sent", "已发送问题"), turn.model, "AI Workspace", "user", {
        sessions: [next, ...sessions.filter((s) => s.id !== base.id)],
        activeSession: next.id,
      });
      void ai.reply(base, turn, linkedTrials);
      if (view !== "ai") go("ai");
      return;
    }
    const requested = requestRun ? draftFromChat(question, base.turns) : undefined;
    if (requested?.rule) clarifyTrial({ ...requested, sessionId: base.id });
    const candidates = linkedTrials.filter((t) => canPublish(t, data.strategies));
    if (wantsPaper && candidates.length === 1) preparePaper({ trial: candidates[0], text: question });
    const next = appendTurn(
      base,
      destination
        ? {
            question,
            answer: tr(
              "Open the linked page to review its current records.",
              "可以打开下方页面查看当前记录。",
            ),
            evidence: tr("Workspace", "工作区"),
          }
        : tracking
          ? {
              question,
              answer: tr(
                "I prepared a signal. Review its schedule and delivery preferences before saving.",
                "已整理成信号草稿，请核对执行频率和提醒条件后保存。",
              ),
              evidence: tr("Signals"),
            }
          : wantsPaper
            ? {
                question,
                answer:
                  linkedTrials.some((t) => t.remote) && !candidates.length
                    ? tr(
                        "Historical experiments are research only. Testnet is not connected.",
                        "历史回测仅用于研究，当前未连接测试网。",
                      )
                    : candidates.length === 1
                      ? tr(
                          "Review the paper settings before publishing.",
                          "已预填模拟盘参数，请核对后发布。",
                        )
                      : tr(
                          "Choose a completed experiment with fills to publish.",
                          "请从有成交的已完成实验中选择要发布的版本。",
                        ),
                evidence: tr("Experiments"),
              }
            : respond(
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
  function editSession(target: Session, patch?: { title: string } | { pinned: boolean }) {
    const label = !patch
      ? tr("Session deleted", "会话已删除")
      : "title" in patch
        ? tr("Session renamed", "会话已重命名")
        : patch.pinned
          ? tr("Session pinned", "会话已置顶")
          : tr("Session unpinned", "已取消置顶");
    log(label, scopeName(target.scope, tr), "AI Workspace", "user", {
      sessions: patch
        ? sessions.map((s) => (s.id === target.id ? { ...s, ...patch } : s))
        : sessions.filter((s) => s.id !== target.id),
      activeSession: !patch && target.id === session?.id ? undefined : session?.id,
    });
  }
  function details(e: Item) {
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
  function newSignal(symbol: Asset = config.initial) {
    setDraft(makeRule(symbol));
    open("signal");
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
      const entry = localEvent({
        kind: "note",
        title: label,
        detail: tr("Notebook updated locally.", "笔记已在本地更新。"),
        area: "Notebook",
        actor: "user",
      });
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
  function draftFromChat(q: string, turns: Session["turns"]) {
    const draft = propose(q, market);
    if (draft.rule || !turns.length || !refine(draft, q) || /不要|停止|取消|暂停|cancel|stop/i.test(q))
      return draft;
    for (let i = turns.length - 1; i >= 0; i--) {
      let prior = propose(turns[i].question, market);
      if (prior.rule) {
        if (interpret(q).asset && interpret(q).asset !== prior.rule.symbol) return draft;
        for (const turn of turns.slice(i + 1)) prior = refine(prior, turn.question) ?? prior;
        return refine(prior, q) ?? draft;
      }
      if (!refine(prior, turns[i].question)) break;
    }
    return draft;
  }
  const linkedId = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const linkedNote = data.notes.find((n) => n.id === linkedId);
  function showItem(a: Asset) {
    log(tr("Price details opened", "查看行情详情"), a, "Watchlist");
    select(a);
    open("asset");
  }
  const remote = useOps();
  // Server cards live on the board (strategies) or the signal tabs (tasks and alerts).
  function showServer(kind: string, ref: string) {
    if (kind === "strategy") go("strategies");
    else {
      switchSignals(kind === "alert" ? "alerts" : "tasks");
      search("");
      go("signals");
    }
    setTimeout(
      () => document.getElementById("work-" + ref)?.scrollIntoView({ block: "center" }),
      150,
    );
  }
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
  const events = (list: Item[]) => <Events data={data} events={list} select={details} />;
  const assetData = assets[asset];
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
            {view === "signals" && (
              <div className="studio-tabs" role="group" aria-label={tr("Signal types", "信号类型")}>
                {(["tasks", "alerts"] as const).map((key) => (
                  <button
                    key={key}
                    data-tab={key}
                    aria-pressed={signalTab === key}
                    onClick={() => {
                      if (key === signalTab) return;
                      switchSignals(key);
                      search("");
                      setJobTarget((prev) => ({ id: "", revision: prev.revision + 1 }));
                    }}
                  >
                    {key === "tasks" ? <ListChecks /> : <Bell />}
                    {key === "tasks" ? tr("Tasks", "任务") : tr("Alerts", "价格提醒")}
                  </button>
                ))}
              </div>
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
            {(view === "signals" || view === "experiments" || view === "strategies") && (
              <ListTools view={view} query={query} search={search} />
            )}
            {!settings && bell}
          </div>
        </header>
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
                  <Strategies
                    strategies={home.strategies.slice(0, 4)}
                    go={go}
                    server={serverItems(remote.items, "strategy").filter((x) =>
                      selected.includes(marketOf(x.spec.symbol as Asset)),
                    )}
                    open={(x) => showServer(x.kind, x.id)}
                  />
                </section>
                <SignalFeed
                  key={"feed-" + prefs.interest}
                  asOf={asOf}
                  jobs={home.jobs}
                  signals={home.signals}
                  onRead={(key) =>
                    write((prev) => ({ ...prev, events: markSignalsRead(prev.events, "feed:" + key) }))
                  }
                  show={(ref) => {
                    focusJob(ref);
                    go("signals");
                  }}
                  server={triggers(remote.events)
                    .slice(0, 5)
                    .map((e) => ({
                      key: "server-" + e.id,
                      title: e.title,
                      source:
                        tr("Server", "服务端") +
                        " · " +
                        (e.kind === "alert"
                          ? tr("Price alert", "价格提醒")
                          : e.kind === "task"
                            ? tr("Research task", "研究任务")
                            : tr("Forward tracking", "前向跟踪")),
                      time: Date.parse(e.created),
                      open: () => showServer(e.kind, e.ref),
                    }))}
                />
              </div>
            </>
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
          {view === "experiments" && <Experiments data={data} query={query} open={experiment} />}
          {view === "experiment" && loaded && selectedTrial?.state === "Running" && (
            <section className="card padded stack">
              <h2>{trialTitle(selectedTrial)}</h2>
              <Progress trial={selectedTrial} />
              <div className="actions start">
                <button className="secondary" onClick={() => stopRun(selectedTrial)}>
                  {tr("Cancel run")}
                </button>
                {selectedTrial.sessionId && sessions.some((s) => s.id === selectedTrial.sessionId) && (
                  <button className="primary" onClick={() => choose(selectedTrial.sessionId)}>
                    {tr("Source chat", "来源对话")}
                  </button>
                )}
              </div>
            </section>
          )}
          {view === "experiment" &&
            loaded &&
            selectedTrial?.remote &&
            selectedTrial.state !== "Running" && (
              <section className="stack">
                <div className="line">
                  <h2>{tr(selectedTrial.state)}</h2>
                  {sessions.some((s) => s.id === selectedTrial.sessionId) && (
                    <button className="secondary" onClick={() => choose(selectedTrial.sessionId)}>
                      {tr("Source chat", "来源对话")}
                    </button>
                  )}
                </div>
                <ResearchPlan proposal={selectedTrial.remote} />
                <ForwardForm key={selectedTrial.id} trial={selectedTrial} />
                {selectedTrial.outcome && <p>{tr(selectedTrial.outcome)}</p>}
                {selectedTrial.result && (
                  <div className="card padded">
                    <TrialReport key={selectedTrial.id} t={selectedTrial} />
                    <small title={selectedTrial.snapshot}>
                      {tr("Data snapshot", "数据快照")} · {selectedTrial.snapshot?.slice(0, 12)}
                    </small>
                  </div>
                )}
              </section>
            )}
          {view === "experiment" &&
            loaded &&
            selectedTrial &&
            !selectedTrial.remote &&
            selectedTrial.state !== "Running" && (
              <ExperimentPage
                key={route}
                start={startRun}
                initial={selectedTrial}
                market={selectedTrial.stock ? "stocks" : "crypto"}
                data={data}
                go={bookNavigate}
                record={(t) => {
                  write((prev) => ({
                    ...prev,
                    trials: [t, ...prev.trials.filter((x) => x.id !== t.id)],
                    events: [
                      localEvent({
                        actor: "user",
                        title: "Experiment · " + t.state,
                        market: t.rule ? marketOf(t.rule.symbol) : marketForText(t.idea),
                        kind: "update",
                        detail: trialTitle(t) + " · " + t.idea,
                      }),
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
                publish={(trial) => preparePaper({ trial })}
              />
            )}
          {view === "experiment" && loaded && !selectedTrial && (
            <p className="empty">{tr("Experiment unavailable", "找不到这个实验")}</p>
          )}
          {view === "missing" && loaded && (
            <p className="empty">{tr("Strategy unavailable", "找不到这个策略")}</p>
          )}
          {deployment && <LiveDetail deployment={deployment} go={go} />}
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
                      {instrument(current.symbol)} · v{current.version} ·{" "}
                      {isStock(current.symbol)
                        ? tr("Local replay", "本地回放")
                        : tr("Paper · Testnet disconnected", "模拟盘 · Testnet 未连接")}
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
                </section>
                <section className="card padded">
                  {source ? (
                    <>
                      <button className="subtle source-btn" onClick={() => experiment(source)}>
                        {tr("View source experiment")} <ArrowRight />
                      </button>
                      <p className="hint">
                        {tr("Local paper capital", "本地模拟本金")} ·{" "}
                        {money(current.capital ?? source.capital)} ·{" "}
                        {paperFill
                          ? tr("Sample fill", "示例成交") + " " + paperFill.id
                          : tr("No paper fills yet", "暂无模拟成交")}
                      </p>
                      <div className="actions start">
                        {!paperFill && current.active && !current.archived && (
                          <button className="secondary" onClick={() => previewFill(current)}>
                            {tr("Simulate one fill", "模拟一次成交")}
                          </button>
                        )}
                        <button className="subtle" onClick={() => go("accounts")}>
                          {tr("Trading accounts")}
                          <ArrowRight size={14} />
                        </button>
                      </div>
                      <h2>{tr("Source backtest", "原始回测")}</h2>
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
              resolveMemory={(index, saved) =>
                write((prev) => ({
                  ...prev,
                  sessions: prev.sessions?.map((s) =>
                    s.id !== session?.id
                      ? s
                      : {
                          ...s,
                          turns: s.turns.map((t, i) =>
                            i === index
                              ? {
                                  ...t,
                                  suggestion: undefined,
                                  evidence: saved
                                    ? tr("Memory saved", "记忆已保存")
                                    : tr("Not saved", "未保存"),
                                  answer: t.model
                                    ? t.answer
                                    : saved
                                      ? tr(
                                          "Memory saved. Manage it in Settings → Memory.",
                                          "记忆已保存，可在设置 → 记忆中管理。",
                                        )
                                      : tr("Memory dismissed.", "未保存这条记忆。"),
                                }
                              : t,
                          ),
                        },
                  ),
                }))
              }
              model={ai.model}
              confirmPlan={(p, q) => {
                if (session) ai.confirm(p, session.id, q);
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
              edit={editSession}
              send={ask}
              notes={data.notes}
              note={saveNote}
              explore={(q) =>
                linkedNote
                  ? handoff("experiment", q, linkedNote)
                  : (() => {
                      const draft = {
                        ...draftFromChat(q, session?.turns.slice(0, -1) ?? []),
                        sessionId: session?.id,
                      };
                      if (draft.rule) clarifyTrial(draft);
                      else experiment(draft);
                    })()
              }
              signal={(q) =>
                linkedNote
                  ? handoff("signal", q, linkedNote)
                  : startJob({ ...jobFrom(q), sessionId: session?.id })
              }
            />
          )}
          {view === "signals" && <ServerSignals tab={signalTab} query={query} />}
          {view === "signals" &&
            remote.enabled &&
            !serverItems(remote.items, tabKind(signalTab)).length && (
              <p className="empty">
                {signalTab === "alerts"
                  ? tr("Ask AI Workspace to monitor a price.", "在 AI Workspace 中设置价格提醒。")
                  : tr("Ask AI Workspace to schedule research.", "在 AI Workspace 中创建定时研究。")}
              </p>
            )}
          {view === "signals" && (
            <details className="sample-signals" open={!remote.enabled}>
              <summary>{tr("Local examples and browser drafts", "本地示例与浏览器草稿")}</summary>
              <Signals
                query={query}
                tab={signalTab}
                go={bookNavigate}
                key={
                  jobTarget.revision +
                  "-" +
                  chosenJob +
                  "-" +
                  data.jobs.find((j) => j.id === chosenJob)?.version
                }
                focus={settings ? "" : chosenJob}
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
            if (type === "server") {
              const [, kind, key] = url.split("/");
              showServer(kind, key);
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
            search("");
            focusJob(j.id);
            save(
              { jobs: [j, ...data.jobs.filter((x) => x.id !== j.id)] },
              "signal",
              "Signal saved",
              j.title + " · Local schedule only.",
              undefined,
              j.market,
            );
            if (view !== "ai") go("signals");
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
            const alertId = id();
            save(
              {
                signals: [
                  { id: alertId, symbol, direction, pct, active: true, createdAt: Date.now() },
                  ...data.signals,
                ],
              },
              "signal",
              "Signal created",
              label(rule) + " from day open. No strategy was changed.",
              undefined,
              marketOf(rule.symbol),
            );
            switchSignals("alerts");
            search("");
            setJobTarget((prev) => ({ id: alertId, revision: prev.revision + 1 }));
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
                // The attachment delete awaited above; apply to the latest notes, not this render's.
                save(
                  (prev) => ({
                    notes: removeNote(prev.notes, note.id),
                    notebookChats: forgetSource(prev.notebookChats, note.id),
                  }),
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
                  write((prev) => ({
                    ...(identity.enabled ? withServer(example, serverPart(prev)) : example),
                    events: [
                      localEvent({
                        title: tr("Demo restored"),
                        kind: "update",
                        detail: tr("Demo restored"),
                        actor: "user",
                      }),
                      ...migrateEvents(example.events),
                    ],
                  }));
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
