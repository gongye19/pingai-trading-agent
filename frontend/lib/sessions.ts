import type { Asset, Market, Data } from "./demo";
import type { Op, OpLink, WorkItem } from "./operations";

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
export type Progress = { stage: (typeof stages)[number]; status: "start" | "done" };
export function createPreview() {
  const start = performance.now();
  let steps: Progress[] = [];
  let text = "";
  const listeners = new Set<() => void>();
  return {
    elapsed: () => Math.round(performance.now() - start),
    steps: () => steps,
    progress(event: Progress) {
      const index = steps.findIndex((s) => s.stage === event.stage && s.status === "start");
      steps =
        index < 0 || event.status === "start"
          ? [...steps, event]
          : steps.map((s, i) => (i === index ? event : s));
      listeners.forEach((notify) => notify());
    },
    append(delta: string) {
      text += delta;
      listeners.forEach((notify) => notify());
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
  steps?: Progress[];
  durationMs?: number;
  [preview]?: ReturnType<typeof createPreview>;
  memorySaved?: import("./research").SavedMemory;
  // Review cards created by this reply. `tool` is the single-card form saved before 2026-12-27.
  tools?: import("./operations").OpLink[];
  tool?: import("./operations").OpLink;
  toolRead?: boolean;
  records?: import("./research").RecordEvidence[];
  recall?: { id: string; version: number; kind: string }[];
  suggestion?: { body: string; kind: "preference" | "lesson" | "thesis"; id?: string };
  model?: string;
  pending?: string;
  error?: boolean;
  // Only an explicit rejection of a regular chat request enables a manual retry.
  retryable?: boolean;
  proposal?: import("./research").Proposal;
  // A paused agent run waiting for the person's decision in chat.
  approval?: import("./research").Approval & {
    decided?: "approved" | "declined";
    closed?: boolean;
  };
  // Set on the turn that reports how a paused run continued after the review.
  decision?: "approved" | "declined" | "conflict" | "unconfirmed";
  // The idea check whose finding this turn reports.
  ideaResult?: string;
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
export function failedChatTurn(turn: Turn, status = 0, partial = false): Turn {
  const retryable =
    !turn.decision &&
    !turn.approval &&
    !partial &&
    [400, 401, 403, 404, 413, 422, 429].includes(status);
  let answer = "Reply interrupted. The request may still complete. Check Activity for the result.";
  if (status === 409)
    answer =
      "This request may already have been handled or expired. Check Activity for the result.";
  else if (turn.decision)
    answer = "The review result is unknown. Check Activity before making another request.";
  else if (retryable) {
    if (status === 429) answer = "The service is busy or out of quota. Try again later.";
    else if (status === 401) answer = "Session expired. Reload to sign in again.";
    else answer = "The server rejected this request. Check your message and permissions.";
  }
  return { ...turn, pending: undefined, error: true, retryable, answer };
}

export function restoreChatTurn(turn: Turn): Turn {
  // Older snapshots used this placeholder for a request interrupted by a reload.
  if (turn.pending || (turn.error && turn.answer === "Request interrupted. Please try again."))
    return failedChatTurn(turn);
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

// A finished idea check reports back into the chat that started it, exactly once.
// Returns undefined when nothing new finished, so callers can skip the write.
export function reportIdeas(
  sessions: Session[],
  items: import("./operations").WorkItem[],
  tr: Translate,
): Session[] | undefined {
  const done = items.filter(
    (i) => i.kind === "idea" && i.session_id && (i.state === "completed" || i.state === "failed"),
  );
  if (!done.length) return undefined;
  let changed = false;
  const next = sessions.map((s) => {
    const reported = new Set(s.turns.map((t) => t.ideaResult));
    const fresh = done.filter((i) => i.session_id === s.id && !reported.has(i.id));
    if (!fresh.length) return s;
    changed = true;
    return { ...s, turns: [...s.turns, ...fresh.map((i) => ideaTurn(i, tr))] };
  });
  return changed ? next : undefined;
}

function ideaTurn(item: import("./operations").WorkItem, tr: Translate): Turn {
  const r = item.result,
    title = item.spec.title ?? tr("Idea", "想法");
  const finding = (report: import("./operations").Finding) =>
    [
      report.verdict && "**" + tr(...verdictText[report.verdict]) + "**",
      report.summary,
      ...(report.figures ?? []).map((f) => "- " + f.label + ": " + f.value),
      report.period,
      report.caveats?.length ? tr("Limitations", "局限") : undefined,
      ...(report.caveats ?? []).map((c) => "· " + c),
    ]
      .filter(Boolean)
      .join("\n");
  const answer =
    item.state === "failed"
      ? tr("The idea check could not finish: ", "想法验证未能完成：") +
        (item.error ?? r.reason ?? tr("unknown error", "未知错误"))
      : [
          item.spec.days &&
            tr("Historical research · ", "历史研究 · ") + item.spec.days + tr(" days", " 天"),
          finding(r),
          item.spec.days !== 30 &&
            r.recent &&
            [
              tr("**Last 30 days**", "**近 30 天**"),
              finding(r.recent),
              r.recent.sources?.join(" · "),
            ]
              .filter(Boolean)
              .join("\n"),
          item.spec.days !== 30 &&
            !r.recent &&
            r.recentError &&
            tr("30-day comparison unavailable · ", "近 30 天对照不可用 · ") + r.recentError,
        ]
          .filter(Boolean)
          .join("\n\n");
  return {
    question: tr("Idea check · ", "想法验证 · ") + title,
    answer,
    model: "PingAI idea check",
    ideaResult: item.id,
    evidence: [r.period, ...(r.sources ?? [])].filter(Boolean).join(" · "),
  };
}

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
  data: Pick<import("./studio").Studio, "sessions" | "activeSession">,
  id: string,
  patch: { title: string } | { pinned: boolean } | undefined,
  now: number,
) {
  const sessions = data.sessions ?? [];
  if (!patch) return {
    sessions: sessions.filter((s) => s.id !== id),
    activeSession: data.activeSession === id ? undefined : data.activeSession,
  };
  const change = "pinned" in patch ? { ...patch, pinnedAt: patch.pinned ? now : undefined } : patch;
  return { sessions: sessions.map((s) => s.id === id ? { ...s, ...change } : s) };
}

// Pin order is independent of conversation activity. Legacy pins retain their relative order.
export type ChatSummary = Pick<Session, "id" | "title" | "pinned" | "pinnedAt"> & {
  turns: Pick<Turn, "question" | "answer">[];
};
export function sessionGroups<T extends ChatSummary>(sessions: T[], query: string) {
  const term = query.trim().toLowerCase();
  const match = (value: string) => value.toLowerCase().includes(term);
  const visible = sessions.filter(
    (s) => !term || match(s.title) || s.turns.some((t) => match(t.question) || match(t.answer)),
  );
  return {
    pinned: visible.filter((s) => s.pinned).sort((a, b) => (b.pinnedAt ?? 0) - (a.pinnedAt ?? 0)),
    recent: visible.filter((s) => !s.pinned),
  };
}
