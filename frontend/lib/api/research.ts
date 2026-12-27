import type { Asset } from "../local/demo";
import { actions, stages, type Progress, type Session } from "../chat/sessions";
import type { Basis, Trial, Studio, simulate } from "../local/studio";
import type { Candle } from "../local/candles";
import { now, onTestnet } from "../local/demo";
import { newTrial, changeRun } from "../local/studio";

export type Plan = {
  side?: "long" | "short";
  name: string;
  symbol: string;
  source?: "yahoo" | "hyperliquid";
  missing?: "fail" | "skip";
  mode: "python" | "dsl";
  condition: string;
  days: number;
  hold: number;
  capital: number;
  amount: number;
  basis: Basis;
  direction: "drops" | "rises";
  pct: number;
  crossing: boolean;
  code: string;
  checks: { closes: number[]; expected: boolean }[];
};
export type Proposal = { id: string; plan: Plan; model: string };
type HistoricalResult = ReturnType<typeof simulate> & { candles: Candle[] };
export type RunReport = {
  status: Trial["state"];
  message: string;
  result?: HistoricalResult;
  recent?: HistoricalResult;
  snapshot?: string;
};
// Keeps the numeric status as the message so callers can still match "409".
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  constructor(status: number, detail: string) {
    super(String(status));
    this.status = status;
    this.detail = detail;
  }
}
let owner: string | undefined;
export function setWorkspace(id?: string) {
  owner = id;
}
async function request(
  path: string,
  method: string,
  body?: unknown,
  stream = false,
  signal?: AbortSignal,
) {
  const timeout = AbortSignal.timeout(
    path.startsWith("chat") ? 145000 : path === "trade" ? 65000 : 20000,
  );
  const res = await fetch("/api/v1/" + path, {
    method,
    redirect: "error",
    headers: {
      "Content-Type": "application/json",
      ...(stream ? { Accept: "application/x-ndjson" } : {}),
      "X-PingAI": "workspace",
      ...(owner ? { "X-Workspace-Id": owner } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: signal ? AbortSignal.any([timeout, signal]) : timeout,
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, typeof body?.detail === "string" ? body.detail : "");
  }
  return res;
}

export async function research<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  return (await request(path, method, body)).json();
}

// A read returns text for this reply only; a write returns its server review card.
export type ChatAction = import("./operations").Op | { kind: string; text: string };
// The run is paused until the person approves or declines this record in chat.
export type Approval = { run: string; id: string; kind: string };
export type RecordEvidence = { id: string; kind: string; state: string; title: string; at: string };
export type SavedMemory = { id: string; version: number; kind: string; body: string };
export type ChatReply = {
  memorySaved?: SavedMemory | null;
  evidence?: RecordEvidence[];
  answer: string;
  access?: "address" | "signing" | null;
  model: string;
  id: string | null;
  plan: Plan | null;
  recall: import("../chat/sessions").Turn["recall"];
  earlier: number;
  actions: ChatAction[];
  approval?: Approval | null;
  sources: string[];
  suggestion?: import("../chat/sessions").Turn["suggestion"];
};
type OnProgress = (event: Progress) => void;
type Delta = (text: string) => void;

function checkedReply(value: ChatReply): ChatReply {
  if (
    typeof value?.answer !== "string" ||
    !Array.isArray(value.actions) ||
    !Array.isArray(value.sources)
  )
    throw new ApiError(502, "Invalid chat reply");
  return value;
}

// Only recognized stages, actions and states pass; any other field is dropped.
const ticker = /^[A-Za-z0-9^][A-Za-z0-9.^=:_-]{0,23}$/;
function progressStep(event: Record<string, unknown>): Progress | undefined {
  const { stage, step, action, status, symbol } = event;
  if ("stage" in event) {
    if (stages.includes(stage as never) && (status === "start" || status === "done"))
      return { stage: stage as (typeof stages)[number], status };
    return undefined;
  }
  if (
    !Number.isInteger(step) ||
    !actions.includes(action as never) ||
    (status !== "start" && status !== "done" && status !== "failed")
  )
    return undefined;
  const symbols = typeof symbol === "string" ? symbol.split(" · ") : [];
  const shown = symbols.length <= 3 && symbols.every((s) => ticker.test(s));
  return {
    step: step as number,
    action: action as (typeof actions)[number],
    status,
    ...(shown && symbols.length ? { symbol: symbol as string } : {}),
  };
}

// Only done commits a turn. Never reopen a POST to fall back to the old protocol.
async function chat(
  path: string,
  body: object,
  onDelta?: Delta,
  onProgress?: OnProgress,
  signal?: AbortSignal,
): Promise<ChatReply> {
  signal?.throwIfAborted();
  const res = await request(path, "POST", body, true, signal);
  signal?.throwIfAborted();
  if (!res.headers.get("content-type")?.startsWith("application/x-ndjson")) {
    const json = await res.json();
    signal?.throwIfAborted();
    return checkedReply(json);
  }
  if (!res.body) throw new ApiError(502, "Missing chat stream");
  const reader = res.body.getReader();
  const cancel = () => void reader.cancel().catch(() => {});
  signal?.addEventListener("abort", cancel, { once: true });
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      signal?.throwIfAborted();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = done ? "" : lines.pop()!;
      for (const line of lines) {
        signal?.throwIfAborted();
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event?.type === "progress") {
          const step = progressStep(event);
          if (step) onProgress?.(step);
          continue;
        }
        if (event?.type === "done") return checkedReply(event.reply);
        if (event?.type === "error" && Number.isInteger(event.status))
          throw new ApiError(event.status, typeof event.detail === "string" ? event.detail : "");
        if (event?.type !== "delta" || typeof event.text !== "string")
          throw new ApiError(502, "Invalid chat event");
        onDelta?.(event.text);
      }
      if (done) throw new ApiError(502, "Chat stream ended before completion");
    }
  } finally {
    signal?.removeEventListener("abort", cancel);
    cancel();
    reader.releaseLock();
  }
}

// Interrupted turns are excluded from server history. Send their text only as context.
export function askModel(
  session: Session,
  question: string,
  onDelta?: Delta,
  onProgress?: OnProgress,
  options: { signal?: AbortSignal; requestId?: string; priorQuestions?: string[] } = {},
) {
  return chat(
    "chat",
    {
      question,
      session_id: session.id,
      request_id: options.requestId ?? crypto.randomUUID(),
      ...(options.priorQuestions?.length ? { prior_questions: options.priorQuestions } : {}),
    },
    onDelta,
    onProgress,
    options.signal,
  );
}

export async function stopChat(sessionId: string, requestId: string) {
  // A successful stop is a barrier even if the earlier request already finished.
  await request("chat/stop", "POST", {
    session_id: sessionId,
    request_id: requestId,
  });
}

export function decideApproval(
  run: string,
  approve: boolean,
  onDelta?: Delta,
  onProgress?: OnProgress,
) {
  return chat("chat/approve", { run, approve }, onDelta, onProgress);
}

export function undoMemory({ id, version }: SavedMemory) {
  return research<{ deleted: boolean }>("memories/delete", "POST", { id, version });
}

// Where a remote backtest read its daily bars.
export function dataName(plan?: { source?: "yahoo" | "hyperliquid" }) {
  return plan?.source === "hyperliquid" ? "Hyperliquid Testnet" : "Yahoo Finance";
}

export function plannedTrial(proposal: Proposal, sessionId: string, idea: string): Trial {
  const { id, plan: p } = proposal;
  return {
    ...newTrial(idea, !onTestnet(p.symbol, p.source)),
    id,
    sessionId,
    date: now(),
    state: "Running",
    remote: proposal,
    rule: { symbol: p.symbol, name: p.name, direction: p.direction, pct: p.pct, amount: p.amount },
    basis: p.basis,
    crossing: p.crossing,
    window: p.days,
    hold: p.hold,
    capital: p.capital,
    started: Date.now(),
  };
}
export function finishRemote(data: Studio, id: string, r: RunReport) {
  const t = data.trials.find((t) => t.remote && t.id === id && t.state === "Running");
  if (!t) return data;
  const stamp = now();
  return changeRun(data, {
    ...t,
    date: stamp,
    state: r.status,
    result: r.result,
    recent: r.recent ?? undefined,
    snapshot: r.snapshot,
    outcome: r.message,
  });
}
export async function pollRun(id: string) {
  const report = await research<RunReport>("runs/" + id);
  if (report.status === "Draft") await research("runs/" + id, "POST");
  return report;
}
