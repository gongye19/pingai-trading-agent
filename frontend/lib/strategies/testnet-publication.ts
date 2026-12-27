import { changedAgent } from "../accounts/execution";
import { searchMarkets, SEARCH_TEXT } from "../api/market";
import { command, prepare, type Ops, type WorkItem } from "../api/operations";
import { ApiError, research, type Plan } from "../api/research";
import type { Trial } from "../local/studio";
import { eligibleExperiment, publishedStrategy } from "./strategy-board";

type Binding = Pick<Ops, "address" | "agentId" | "signing">;
type Budget = { capital: number; usd: number };
export type Review = Binding & { previous?: WorkItem };

export async function hasPerpetual(symbol: string) {
  if (!SEARCH_TEXT.test(symbol)) return false;
  const result = await searchMarkets(symbol);
  if (
    result.source !== "Hyperliquid Testnet" ||
    result.query !== symbol ||
    !Array.isArray(result.markets)
  )
    throw new ApiError(502, "");
  return result.markets.some(
    (m) => m.coin === symbol && m.kind === "perp" && m.id === "hl:" + symbol,
  );
}

export function validBudget({ capital, usd }: Budget) {
  return (
    [capital, usd].every((value) => Number.isFinite(value) && Number(value.toFixed(2)) === value) &&
    capital <= 10000000 &&
    usd >= 10 &&
    usd <= 1000 &&
    usd <= capital
  );
}

export function sameSigner(review: Binding, current: Binding) {
  return (
    !!review.address &&
    /^0x[\da-f]{40}$/i.test(review.address) &&
    review.signing === true &&
    current.signing === true &&
    review.address.toLowerCase() === current.address?.toLowerCase() &&
    !changedAgent(review, current.agentId)
  );
}

export function strategyFor(items: WorkItem[], source: string) {
  return items.find((item) => item.kind === "strategy" && item.source_id === source);
}

export function sameVersion(a?: WorkItem, b?: WorkItem) {
  return a?.id === b?.id && a?.revision === b?.revision && a?.state === b?.state;
}

// A click approves exactly the displayed, frozen backtest, signer and budget.
// The host still requires a versioned draft followed by an explicit start.
export async function publishTestnet(
  trial: Trial,
  review: Review,
  budget: Budget,
  stillOpen: () => boolean,
) {
  const source = trial.id,
    plan = trial.remote?.plan;
  const conflict = () => new ApiError(409, "");
  if (!plan || !eligibleExperiment(trial) || !validBudget(budget) || !stillOpen()) throw conflict();
  const before = await research<Ops>("operations");
  const previous = strategyFor(before.items, source);
  if (
    !sameSigner(review, before) ||
    !sameVersion(previous, review.previous) ||
    (previous && publishedStrategy(previous)) ||
    !stillOpen()
  )
    throw conflict();

  const draft = await prepare<WorkItem>({
    kind: "publish",
    target: source,
    executionMode: "testnet",
    capital: budget.capital,
    usd: budget.usd,
  });
  const matches = (item: WorkItem) => {
    const s = item.spec as typeof item.spec & Partial<Plan>;
    const sameRule =
      s.mode === plan.mode &&
      (plan.mode === "python"
        ? s.code === plan.code
        : s.basis === plan.basis && s.direction === plan.direction && s.pct === plan.pct);
    return (
      sameRule &&
      item.kind === "strategy" &&
      item.source_id === source &&
      s.symbol === plan.symbol &&
      s.condition === plan.condition &&
      s.side === (plan.side ?? "long") &&
      s.days === plan.days &&
      s.hold === plan.hold &&
      s.crossing === plan.crossing &&
      s.capital === budget.capital &&
      s.amount === budget.usd &&
      (s.source ?? "yahoo") === (plan.source ?? "yahoo")
    );
  };
  if (
    !draft?.id ||
    draft.state !== "draft" ||
    !Number.isInteger(draft.revision) ||
    draft.revision < 1 ||
    !matches(draft) ||
    (previous &&
      (draft.id !== previous.id ||
        draft.revision < previous.revision ||
        draft.revision > previous.revision + 1))
  )
    throw conflict();

  if (draft.spec.executionMode === "simulation") {
    // Older APIs may return a fallback. Never cancel an existing review.
    if (!previous && draft.revision === 1) {
      const cancelled = await command(draft, "cancel");
      if (cancelled.id !== draft.id || cancelled.state !== "cancelled") throw conflict();
    }
    throw new ApiError(422, "unsupported-perpetual");
  }
  const authorized = (item: WorkItem) =>
    item.spec.executionMode === "testnet" &&
    item.spec.account?.toLowerCase() === review.address?.toLowerCase() &&
    !changedAgent(item.spec, review.agentId);
  if (!authorized(draft) || !stillOpen()) throw conflict();

  const latest = await research<Ops>("operations");
  const current = strategyFor(latest.items, source);
  if (
    !sameSigner(review, latest) ||
    !current ||
    !sameVersion(draft, current) ||
    !matches(current) ||
    !authorized(current) ||
    !stillOpen()
  )
    throw conflict();

  const started = await command(draft, "start");
  if (
    started?.id !== draft.id ||
    started.state !== "active" ||
    !(started.revision > draft.revision) ||
    !matches(started) ||
    !authorized(started)
  )
    throw new ApiError(502, "");
}
