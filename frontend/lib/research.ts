import { facts } from "./report-facts";
import type { Asset } from "./demo";
import type { Session } from "./sessions";
import type { Basis, Trial, Studio, simulate } from "./studio";
import type { Candle } from "./candles";
import { isStock, now } from "./demo";
import { newTrial, changeRun } from "./studio";

export type Plan = {
  name: string;
  symbol: Asset;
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
  const res = await fetch("/api/research/" + path, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-PingAI": "workspace",
      ...(owner ? { "X-Workspace-Id": owner } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(path === "chat" ? 110000 : path === "trade" ? 65000 : 20000),
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, typeof body?.detail === "string" ? body.detail : "");
  }
  return res.json();
}

export async function askModel(session: Session, question: string, trials: Trial[]) {
  const history = session.turns
    .filter((t) => t.model && !t.error && !t.tool && !t.toolRead)
    .slice(-6)
    .map((t) => {
      const run = trials.find((r) => r.id === t.proposal?.id);
      const summary = run && { state: run.state, ...facts(run) };
      const plan = t.proposal?.plan;
      const context = JSON.stringify({
        summary,
        answer: t.answer.slice(0, 600),
        plan: plan && { ...plan, checks: undefined, code: plan.code.slice(0, 650) },
      });
      return [t.question.slice(0, 1400), context.slice(0, 2400)];
    });
  return research<{
    answer: string;
    model: string;
    id: string | null;
    plan: Plan | null;
    recall: import("./sessions").Turn["recall"];
    earlier: number;
    action?: import("./operations").Op;
    suggestion?: import("./sessions").Turn["suggestion"];
  }>("chat", "POST", { question, history, session_id: session.id });
}

export function plannedTrial(proposal: Proposal, sessionId: string, idea: string): Trial {
  const { id, plan: p } = proposal;
  return {
    ...newTrial(idea, isStock(p.symbol)),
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
    stamp,
  );
}
export async function pollRun(id: string) {
  const report = await research<RunReport>("runs/" + id);
  if (report.status === "Draft") await research("runs/" + id, "POST");
  return report;
}
