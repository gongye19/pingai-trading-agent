import type { Asset } from "./demo";
import type { Session } from "./sessions";
import type { Basis, Trial, Studio, simulate } from "./studio";
import type { Candle } from "./candles";
import { now, onTestnet } from "./demo";
import { newTrial, changeRun } from "./studio";

export type Plan = {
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
export async function research<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch("/api/v1/" + path, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-PingAI": "workspace",
      ...(owner ? { "X-Workspace-Id": owner } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(
      path.startsWith("chat") ? 145000 : path === "trade" ? 65000 : 20000,
    ),
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, typeof body?.detail === "string" ? body.detail : "");
  }
  return res.json();
}

// A read returns text for this reply only; a write returns its server review card.
export type ChatAction = import("./operations").Op | { kind: string; text: string };
// The run is paused until the person approves or declines this record in a dialog.
export type Approval = { run: string; id: string; kind: string };
export type RecordEvidence = { id: string; kind: string; state: string; title: string; at: string };
export type ChatReply = {
  evidence?: RecordEvidence[];
  answer: string;
  model: string;
  id: string | null;
  plan: Plan | null;
  recall: import("./sessions").Turn["recall"];
  earlier: number;
  actions: ChatAction[];
  approval?: Approval | null;
  sources: string[];
  suggestion?: import("./sessions").Turn["suggestion"];
};
// The server rebuilds history from the synced session, so only the question is sent.
export function askModel(session: Session, question: string) {
  return research<ChatReply>("chat", "POST", { question, session_id: session.id });
}
// Resumes the paused run once; a second decision on the same run is refused (409).
// Where a remote backtest read its daily bars.
export function dataName(plan?: { source?: "yahoo" | "hyperliquid" }) {
  return plan?.source === "hyperliquid" ? "Hyperliquid Testnet" : "Yahoo Finance";
}

export function decideApproval(run: string, approve: boolean) {
  return research<ChatReply>("chat/approve", "POST", { run, approve });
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
  return changeRun(
    data,
    {
      ...t,
      date: stamp,
      state: r.status,
      result: r.result,
      recent: r.recent ?? undefined,
      snapshot: r.snapshot,
      outcome: r.message,
    },
  );
}
export async function pollRun(id: string) {
  const report = await research<RunReport>("runs/" + id);
  if (report.status === "Draft") await research("runs/" + id, "POST");
  return report;
}
