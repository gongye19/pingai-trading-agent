import type { FallbackReason, PriceType, PriceVenue } from "../api/sources";
import type { Trial } from "../local/studio";
import type { Asset, Market, Data } from "../local/demo";
import type { Op, OpLink, WorkItem } from "../api/operations";

export type Scope =
  | { entry: "workspace" }
  | { entry: "market"; markets: Market[] }
  | { entry: "strategy"; strategy: string }
  | { entry: "notebook"; note: string; excerpt?: string };

// Never substitute another action on a stale chat card.
export function chatCommand(link: OpLink, item: WorkItem) {
  if (
    link.id !== item.id ||
    link.kind !== item.kind ||
    link.revision !== item.revision ||
    item.kind === "idea"
  )
    return;
  const op = link.operation;
  if (op === "delete" && Number.isInteger(link.revision) &&
      (item.kind === "task" || item.kind === "alert") &&
      item.state !== "draft" && item.state !== "deleted" &&
      link.tracking === (item.kind === "alert" && !!item.spec.side)) return op;
  if (item.state === "paused" && op === "resume") return op;
  if (item.state === "active" && (op === "pause" || op === "run")) return op;
}

// A live preview belongs to one pending turn. JSON snapshots never contain partial text.
export const preview = Symbol("pending reply");
export const stages = [
  "research",
  "market",
  "account",
  "experiment",
  "monitor",
  "memory",
  "review",
] as const;
// What one tool call does, as the server names it. Never a tool name or argument.
export const actions = [
  "check_order",
  "check_price",
  "compute",
  "control_task",
  "find_hyperliquid_market",
  "prepare_order_alert",
  "prepare_publish",
  "prepare_trade",
  "read_candles",
  "read_defi",
  "read_experiment",
  "read_fundamentals",
  "read_funding",
  "read_market",
  "read_news",
  "read_order_book",
  "read_price_history",
  "read_search_trends",
  "read_sentiment",
  "read_testnet_account",
  "read_testnet_history",
  "read_workspace",
  "read_x_posts",
  "read_yields",
  "save_memory",
  "search_news",
  "search_tickers",
  "search_web",
  "send_trade",
  "start_alert",
  "start_backtest",
  "start_idea_check",
  "start_order_alert",
  "start_publish",
  "start_task",
] as const;
export type StageProgress = {
  stage: (typeof stages)[number];
  status: "start" | "done";
};
// One call: start, then done or failed. Servers before 2026-12-27 send stages only.
const failureReasons = ["invalid", "unavailable", "data_issue", "budget", "limited"] as const;
export type StepProgress = {
  reason?: (typeof failureReasons)[number];
  step: number;
  action: (typeof actions)[number];
  status: "start" | "done" | "failed";
  symbol?: string;
  detail?: StepDetail;
};
export type Progress = StageProgress | StepProgress;
const counts = [
  "days",
  "hours",
  "depth",
  "count",
  "bars",
  "positions",
  "orders",
  "intervalSeconds",
  "minutes",
] as const;
const amounts = ["price", "bid", "ask", "usd", "quantity", "threshold"] as const;
type StepDetail = {
  venue?: PriceVenue;
  asOf?: string;
  tradingDay?: string;
  priceType?: PriceType;
  fallbackReason?: FallbackReason;
  leverage?: number;
  cross?: boolean;
  interval?: string;
  direction?: "above" | "below";
  basis?: "price" | "utc_open";
  matches?: string[];
  side?: "buy" | "sell";
  state?: string;
} & Partial<Record<(typeof counts)[number], number>> &
  Partial<Record<(typeof amounts)[number], string>>;

const ticker = (s: unknown): s is string =>
  typeof s === "string" &&
  !/^(0x|\d+$)/i.test(s) &&
  /^(?:@[0-9]{1,6}|(?:[a-z][a-z0-9]{0,5}:)?\^?k?[A-Z0-9][A-Z0-9.=_-]{0,11}(?:\/[A-Z0-9]{1,8})?)$/.test(s);

function stepDetail(value: unknown, priceRead: boolean) {
  if (!value || typeof value !== "object") return;
  const input = value as Record<string, unknown>;
  const out: StepDetail = {};
  if (priceRead) {
    const { venue, fallbackReason, asOf, priceType, tradingDay } = input;
    if (venue === "alpha-vantage" || venue === "yahoo" || venue === "hyperliquid-testnet")
      out.venue = venue;
    if (
      (out.venue && priceType === "close") ||
      (venue === "alpha-vantage" && priceType === "delayed") ||
      (venue === "yahoo" && priceType === "latest") ||
      (venue === "hyperliquid-testnet" && priceType === "mid")
    ) out.priceType = priceType;
    if (out.venue && typeof asOf === "string" &&
        /^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2}))?$/.test(asOf) &&
        Number.isFinite(Date.parse(asOf)))
      out.asOf = asOf;
    if (out.venue && typeof tradingDay === "string" && /^\d{4}-\d{2}-\d{2}$/.test(tradingDay) &&
        Number.isFinite(Date.parse(tradingDay)))
      out.tradingDay = tradingDay;
    if (venue === "yahoo" && typeof fallbackReason === "string" &&
        /^(no_access|limit|unavailable|out_of_date|incomplete|split|unsupported_symbol|no_data)$/.test(fallbackReason))
      out.fallbackReason = fallbackReason as FallbackReason;
  }
  for (const key of counts) {
    const n = input[key];
    if (typeof n === "number" && Number.isSafeInteger(n) && n >= 0 && n <= 1_000_000) out[key] = n;
  }
  for (const key of amounts) {
    const n = input[key];
    if (typeof n === "string" && /^(?:0|[1-9]\d{0,10})(?:\.\d{1,12})?$/.test(n)) out[key] = n;
  }
  const { interval, matches, side, state, direction, basis, leverage, cross } = input;
  if (typeof leverage === "number" && Number.isInteger(leverage) && leverage >= 1 && leverage <= 50 && typeof cross === "boolean") {
    out.leverage = leverage;
    out.cross = cross;
  }
  if (direction === "above" || direction === "below") out.direction = direction;
  if (basis === "price" || basis === "utc_open") out.basis = basis;
  if (typeof interval === "string" && /^(1m|5m|15m|1h|4h|1d|1w)$/.test(interval)) out.interval = interval;
  if (Array.isArray(matches)) {
    const safe = matches.filter(ticker).slice(0, 3);
    if (safe.length) out.matches = safe;
  }
  if (side === "buy" || side === "sell") out.side = side;
  if (
    typeof state === "string" &&
    /^(review|submitting|submitted|unknown|resting|open|partial|filled|cancel_incomplete|cancelled|canceled|rejected|expired|applied|twap_active|unknownOid|paused|triggered|active|running_in_background|already_running|backtest_running_in_experiments)$/.test(
      state,
    )
  )
    out.state = state;
  return Object.keys(out).length ? out : undefined;
}

// Use the same allowlist for the stream and saved history. Never carry raw tool payloads.
export function progressStep(value: unknown): Progress | undefined {
  if (!value || typeof value !== "object") return;
  const { stage, step, action, status, symbol, detail, reason } = value as Record<string, unknown>;
  if ("step" in value) {
    if (
      typeof step !== "number" ||
      !Number.isSafeInteger(step) ||
      step <= 0 ||
      !actions.includes(action as never) ||
      (status !== "start" && status !== "done" && status !== "failed")
    )
      return;
    const symbols = typeof symbol === "string" ? symbol.split(" · ") : [];
    const safe = stepDetail(detail, status === "done" &&
      (action === "check_price" || action === "read_price_history" || action === "search_tickers"));
    const issue = status === "failed" && failureReasons.find((key) => reason === key);
    return {
      step,
      action: action as StepProgress["action"],
      status,
      ...(symbols.length && symbols.length <= 3 && symbols.every(ticker)
        ? { symbol: symbols.join(" · ") }
        : {}),
      ...(safe ? { detail: safe } : {}),
      ...(issue ? { reason: issue } : {}),
    };
  }
  if (stages.includes(stage as never) && (status === "start" || status === "done"))
    return { stage: stage as StageProgress["stage"], status };
}

type RequestPhase = "syncing" | "waiting" | "approval" | "refreshing";
export type ReplyPhase = RequestPhase | "progress" | "streaming";

export function createPreview(initial: RequestPhase = "waiting") {
  const start = performance.now();
  let phase: ReplyPhase = initial;
  let steps: Progress[] = [];
  let latest: StepProgress | undefined;
  let text = "";
  const listeners = new Set<() => void>();
  function update(next: ReplyPhase) {
    phase = next;
    listeners.forEach((notify) => notify());
  }
  return {
    phase: () => phase,
    requestPhase: (next: RequestPhase) => update(next),
    elapsed: () => Math.round(performance.now() - start),
    steps: () => steps,
    // The call that changed last, so the title can say what just finished.
    latest: () => latest,
    progress(event: Progress) {
      if ("step" in event) {
        const known = steps.find((s): s is StepProgress => "step" in s && s.step === event.step);
        if (known && (known.action !== event.action || known.status !== "start")) return;
        const merged = { ...known, ...event };
        if (known?.detail && event.detail) merged.detail = { ...known.detail, ...event.detail };
        steps = known ? steps.map((s) => (s === known ? merged : s)) : [...steps, merged];
        latest = merged;
      } else {
        const index = steps.findIndex(
          (s) => "stage" in s && s.stage === event.stage && s.status === "start",
        );
        steps =
          index < 0 || event.status === "start"
            ? [...steps, event]
            : steps.map((s, i) => (i === index ? event : s));
      }
      update("progress");
    },
    append(delta: string) {
      if (!delta) return;
      text += delta;
      update("streaming");
    },
    read: () => text,
    subscribe(notify: () => void) {
      listeners.add(notify);
      return () => {
        listeners.delete(notify);
      };
    },
  };
}

export type Turn = {
  sources?: string[];
  access?: "address" | "signing" | null;
  priorQuestions?: string[];
  interrupted?: boolean;
  steps?: Progress[];
  durationMs?: number;
  [preview]?: ReturnType<typeof createPreview>;
  alertForm?: import("./alert-form").AlertForm;
  memorySaved?: import("../api/research").SavedMemory;
  // Review cards created by this reply. `tool` is the single-card form saved before 2026-12-27.
  tools?: import("../api/operations").OpLink[];
  tool?: import("../api/operations").OpLink;
  toolRead?: boolean;
  records?: import("../api/research").RecordEvidence[];
  recall?: { id: string; version: number; kind: string }[];
  suggestion?: { body: string; kind: "preference" | "lesson" | "thesis"; id?: string };
  model?: string;
  pending?: string;
  stopping?: boolean;
  error?: boolean;
  // Only an explicit rejection of a regular chat request enables a manual retry.
  retryable?: boolean;
  workspaceLost?: boolean;
  proposal?: import("../api/research").Proposal;
  // A paused agent run waiting for the person's decision in chat.
  approval?: import("../api/research").Approval & {
    decided?: "approved" | "declined";
    closed?: boolean;
  };
  // Set on the turn that reports how a paused run continued after the review.
  decision?: "approved" | "declined" | "conflict" | "unconfirmed";
  // The idea check whose finding this turn reports.
  ideaResult?: string;
  trialResult?: string;
  resultTitle?: string;
  question: string;
  answer: string;
  symbol?: Asset;
  evidence: string;
};
export type Session = {
  pinned?: boolean;
  pinnedAt?: number;
  id: string;
  title: string;
  scope: Scope;
  turns: Turn[];
};

// The server can finish a turn even if the connection drops. A partial stream,
// a conflict, or a gateway error is not proof that the request was rejected.
export function failedChatTurn(turn: Turn, status = 0, partial = false, detail = ""): Turn {
  const retryable =
    !turn.decision &&
    !turn.approval &&
    !partial &&
    [400, 401, 403, 404, 413, 422, 429].includes(status);
  let answer = "Reply interrupted. The request may still complete. Check notifications and related records.";
  if (status === 409)
    answer =
      "This request may already have been handled or expired. Check notifications and related records.";
  else if (turn.decision)
    answer = "The review result is unknown. Check notifications and related records before making another request.";
  else if (status === 429 && detail === "Daily AI request limit reached. Resets at 00:00 UTC.")
    answer = partial
      ? "Daily AI limit reached during this reply. Check notifications and related records before retrying after 00:00 UTC."
      : "Daily AI limit reached. Try again after 00:00 UTC.";
  else if (retryable) {
    if (status === 429) answer = "The service is busy or out of quota. Try again later.";
    else if (status === 401)
      return { ...turn, pending: undefined, error: true, retryable, workspaceLost: true,
        answer: "Workspace connection lost. Your question was not sent." };
    else answer = "The server rejected this request. Check your message and permissions.";
  }
  return { ...turn, pending: undefined, error: true, retryable, answer };
}

export function restoreChatTurn(turn: Turn): Turn {
  if (turn.error && turn.retryable && turn.answer === "Session expired. Reload to sign in again.")
    return failedChatTurn(turn, 401);
  if (turn.steps !== undefined) {
    const steps = Array.isArray(turn.steps) ? turn.steps.map(progressStep).filter(s => !!s) : [];
    turn = { ...turn, steps };
  }
  // Older snapshots used this placeholder for a request interrupted by a reload.
  if (turn.pending || (turn.error && turn.answer === "Request interrupted. Please try again."))
    return failedChatTurn(turn);
  if (turn.error && turn.answer?.includes("Check Activity"))
    return {...turn,answer:turn.answer.replace("Check Activity for the result.", "Check notifications and related records.").replace("Check Activity before", "Check notifications and related records before")};
  return turn;
}

// A saved chat link is not proof that the exchange request is still pending.
export function approvalState(
  approval: NonNullable<Turn["approval"]>,
  records: Op[],
  revision?: number,
) {
  if (approval.decided) return approval.decided;
  if (approval.closed) return "closed";
  const trade = records.find((t) => t.id === approval.id && t.kind === approval.kind);
  if (!trade) return "unavailable";
  if (trade.kind !== "trade")
    return trade.state === "draft" && trade.revision === revision ? "ready" : "closed";
  if (trade.state !== "review" || (trade.expires && !(Date.parse(trade.expires) > Date.now())))
    return "closed";
  return "ready";
}

// Commit the decision and its reply together, only after the server responds.
export function finishTurn(turns: Turn[], pending: string, result: Turn, run?: string): Turn[] {
  return turns.map((turn) => {
    if (turn.pending === pending) return result;
    if (!run || turn.approval?.run !== run) return turn;
    const decided = result.decision;
    if (decided === "conflict") return { ...turn, approval: { ...turn.approval, closed: true } };
    if (decided === "approved" || decided === "declined")
      return { ...turn, approval: { ...turn.approval, decided } };
    return turn;
  });
}

export function appendTurn(session: Session, turn: Turn): Session {
  return {
    ...session,
    title: session.title || turn.question.slice(0, 64),
    turns: [...session.turns, turn],
  };
}

type Translate = (en: string, zh?: string) => string;
const verdictText: Record<string, [string, string]> = {
  supported: ["Supported", "成立"],
  refuted: ["Not supported", "不成立"],
  mixed: ["Mixed", "部分成立"],
  inconclusive: ["Inconclusive", "无法判断"],
};

// A result may arrive during another request. Wait for that reply before appending it.
function deliver(
  sessions: Session[],
  marker: "ideaResult" | "trialResult",
  results: { sessionId: string; id: string; turn: () => Turn }[],
) {
  if (!results.length) return;
  let changed = false;
  const next = sessions.map((s) => {
    if (s.scope?.entry !== "workspace" || s.turns.some((t) => t.pending)) return s;
    const reported = new Set(s.turns.map((t) => t[marker]));
    const fresh: Turn[] = [];
    for (const result of results) {
      if (result.sessionId !== s.id || reported.has(result.id)) continue;
      reported.add(result.id);
      fresh.push(result.turn());
    }
    if (!fresh.length) return s;
    changed = true;
    return { ...s, turns: [...s.turns, ...fresh] };
  });
  return changed ? next : undefined;
}

export function brief(text: string, limit = 150) {
  // Keep decimals and abbreviations such as U.S. intact.
  const line = text
    .trim()
    .split(/\n|(?<=[。！？!?])|(?<=\.)(?<!\b[a-z]\.)\s+/i, 1)[0]
    .trim();
  if (line.length <= limit) return line;
  return (
    line
      .slice(0, limit - 1)
      .replace(/[+−-]?\d[\d.,]*$/, "")
      .trimEnd() + "…"
  );
}

function findingLine(
  title: string,
  verdict: string,
  summary: string,
  figures: string[],
  tr: Translate,
) {
  const subject = brief(title, 44) || tr("This idea", "这个想法");
  const uncertain = /inconclusive|无法判断/i.test(verdict);
  const conclusion = brief(summary, 118);
  let line =
    conclusion ||
    (verdict
      ? tr(subject + " — " + verdict, subject + "，" + verdict)
      : tr("Checked " + subject, "已验证" + subject));
  if (uncertain && !/inconclusive|unclear|insufficient|cannot|无法判断|不足|不明确/i.test(line))
    line = tr("Inconclusive — ", "无法判断，") + line;
  // A lookback such as “90 days” isn't the measured result.
  const measured = (text: string) =>
    /\d/.test(text.replace(/\d+[\s-]*(?:days?\b|weeks?\b|months?\b|天|日|周|个月)/gi, ""));
  const number = figures.find((v) => v.length <= 56 && measured(v));
  if (number && !measured(line) && line.length + number.length <= 145)
    line = line.replace(/[。.！!]+$/, "") + tr(" (" + number + ").", "（" + number + "）。");
  return line;
}

function ideaAnswer(item: WorkItem, tr: Translate) {
  const r = item.result;
  const title = item.spec.title || item.spec.symbols?.join(", ") || "";
  if (item.state === "failed") {
    const name = brief(title, 44) || tr("this idea", "这个想法");
    const reason = brief(item.error || r.reason || "", 70);
    return (
      tr("I couldn’t finish checking " + name, "未能完成「" + name + "」的验证") +
      (reason ? tr(" (" + reason + ").", "（" + reason + "）。") : tr(".", "。"))
    );
  }
  return findingLine(
    title,
    r.verdict ? tr(...verdictText[r.verdict]) : "",
    r.summary || "",
    (r.figures ?? [])
      .filter((f) => /\d/.test(f.value))
      .map((f) => (f.label + " " + f.value).replace(/\s+/g, " ").trim()),
    tr,
  );
}

// Old receipts used the question as a heading and embedded an entire report in the answer.
// Present a short version without mutating the saved turn or inventing a new user message.
export function ideaReceipt(turn: Turn, item: WorkItem | undefined, tr: Translate) {
  if (!turn.question && turn.answer.length <= 150 && !turn.answer.includes("\n"))
    return turn.answer;
  if (item && (item.state === "completed" || item.state === "failed")) return ideaAnswer(item, tr);
  const title = turn.question.replace(/^(Idea check|想法验证)\s*·\s*/i, "");
  const lines = turn.answer
    .split(/\*\*(?:Last 30 days|近 30 天)\*\*/i, 1)[0]
    .split("\n")
    .map((s) => s.trim())
    .filter((s) => s && !/^(Historical research|历史研究)\s*·/.test(s));
  const verdict = lines[0]?.startsWith("**") ? lines.shift()!.replaceAll("**", "") : "";
  return findingLine(
    title,
    verdict,
    lines[0] || "",
    lines.filter((s) => s.startsWith("- ")).map((s) => s.slice(2)),
    tr,
  );
}

export function reportIdeas(sessions: Session[], items: WorkItem[], tr: Translate) {
  return deliver(
    sessions,
    "ideaResult",
    items.flatMap((item) =>
      item.kind === "idea" && item.session_id && ["completed", "failed"].includes(item.state)
        ? [
            {
              sessionId: item.session_id,
              id: item.id,
              turn: () => ({
                question: "",
                ideaResult: item.id,
                resultTitle: brief(item.spec.title || "", 52),
                answer: ideaAnswer(item, tr),
                evidence: [item.result.period, ...(item.result.sources ?? [])]
                  .filter(Boolean)
                  .join(" · "),
              }),
            },
          ]
        : [],
    ),
  );
}

function trialAnswer(t: Trial, tr: Translate) {
  const name = brief(t.remote!.plan.name, 56);
  if (t.state !== "Completed") {
    const status =
      t.state === "Cancelled"
        ? tr("Backtest cancelled", "回测已取消")
        : t.state === "Needs data"
          ? tr("Backtest needs data", "回测数据不足")
          : tr("Backtest failed", "回测失败");
    return [name, status, t.outcome && brief(tr(t.outcome))].filter(Boolean).join(" · ");
  }
  const r = t.result!;
  if (!Number.isFinite(r.net) || !Number.isFinite(r.drawdown))
    return name + tr(" — backtest finished, metrics unavailable.", " 回测已完成，指标暂不可用。");
  return [
    name,
    t.window + tr("-day backtest", " 天回测"),
    tr("Net P&L ", "净盈亏 ") + (r.net > 0 ? "+" : "") + r.net.toFixed(2) + " USD",
    tr("Max drawdown ", "最大回撤 ") + r.drawdown.toFixed(2) + "%",
  ].join(" · ");
}

export function reportTrials(sessions: Session[], trials: Trial[], tr: Translate) {
  return deliver(
    sessions,
    "trialResult",
    trials.flatMap((t) =>
      t.sessionId &&
      t.remote?.plan &&
      t.remote.id === t.id &&
      !t.id.startsWith("sample-") &&
      (t.state === "Completed"
        ? !!t.result
        : ["Failed", "Cancelled", "Needs data"].includes(t.state))
        ? [
            {
              sessionId: t.sessionId,
              id: t.id,
              turn: () => ({
                question: "",
                trialResult: t.id,
                answer: trialAnswer(t, tr),
                evidence: "",
              }),
            },
          ]
        : [],
    ),
  );
}

export function backgroundTasks(sessionId: string | undefined, items: WorkItem[], trials: Trial[]) {
  if (!sessionId) return [];
  const ideas = items
    .filter((i) => i.kind === "idea" && i.session_id === sessionId && i.state === "active")
    .map((i) => ({
      kind: "idea" as const,
      id: i.id,
      title: i.spec.title || i.spec.symbols?.join(", ") || i.spec.hypothesis || i.question,
      days: i.spec.days,
    }));
  const runs = trials
    .filter(
      (t) =>
        t.remote?.plan &&
        t.remote.id === t.id &&
        !t.id.startsWith("sample-") &&
        t.sessionId === sessionId &&
        t.state === "Running",
    )
    .map((t) => ({
      kind: "trial" as const,
      id: t.id,
      title: t.remote!.plan.name || t.idea,
      days: t.remote!.plan.days ?? t.window,
      trial: t,
    }));
  return [...ideas, ...runs];
}

export type BackgroundTask = ReturnType<typeof backgroundTasks>[number];

// Chat entry points get only the strategy facts they are allowed to use.
// A notebook handoff already contains the selected text as its first turn.
export function sessionFacts(scope: Scope, data: Data): Pick<Data, "strategies" | "events"> {
  if (scope.entry === "market" || scope.entry === "notebook") return { strategies: [], events: [] };
  const strategies =
    scope.entry === "strategy"
      ? data.strategies.filter((s) => s.id === scope.strategy)
      : data.strategies;
  const ids = new Set(strategies.map((s) => s.id));
  return { strategies, events: data.events.filter((e) => e.strategy && ids.has(e.strategy)) };
}

// Apply sidebar actions to the latest snapshot, including any replies that arrived meanwhile.
export function editConversation(
  data: Pick<import("../local/studio").Studio, "sessions" | "activeSession">,
  id: string,
  patch: { title: string } | { pinned: boolean } | undefined,
  now: number,
) {
  const sessions = data.sessions ?? [];
  if (!patch)
    return {
      sessions: sessions.filter((s) => s.id !== id),
      activeSession: data.activeSession === id ? undefined : data.activeSession,
    };
  const change = "pinned" in patch ? { ...patch, pinnedAt: patch.pinned ? now : undefined } : patch;
  return { sessions: sessions.map((s) => (s.id === id ? { ...s, ...change } : s)) };
}

// Pin order is independent of conversation activity. Legacy pins retain their relative order.
export type ChatSummary = Pick<Session, "id" | "title" | "pinned" | "pinnedAt"> & {
  turns: Pick<Turn, "question" | "answer" | "ideaResult" | "trialResult">[];
};
export function sessionGroups<T extends ChatSummary>(sessions: T[], query: string) {
  const term = query.trim().toLowerCase();
  const match = (value: string) => value.toLowerCase().includes(term);
  const visible = sessions.filter(
    (s) =>
      !term ||
      match(s.title) ||
      s.turns.some(
        (t) => (!t.ideaResult && !t.trialResult && match(t.question)) || match(t.answer),
      ),
  );
  return {
    pinned: visible.filter((s) => s.pinned).sort((a, b) => (b.pinnedAt ?? 0) - (a.pinnedAt ?? 0)),
    recent: visible.filter((s) => !s.pinned),
  };
}
