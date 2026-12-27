import { research } from "./research";
import { changedAgent } from "../accounts/execution";

export type PlanKind = "iceberg" | "trailing" | "multi_leg" | "conditional" | "copy";
type Leg = { symbol: string; side: "buy" | "sell"; reduce: boolean; usd: number };
type Condition = { symbol: string; direction: "above" | "below"; price: number };
type Spec = {
  kind: PlanKind;
  durationMinutes: number;
  legs: Leg[];
  count?: number;
  intervalSeconds?: number;
  limit?: number;
  trailPct?: number;
  conditions?: Condition[];
  leader?: string;
};
type Binding = { address: string; agentId: string | null };
export type AdvancedPlan = Binding & {
  id: string;
  revision: number;
  state: "review" | "active" | "executing" | "completed" | "stopped" | "cancelled" | "expired";
  spec: Spec;
  budgetUsd: string;
  completed: number;
  total: number;
  expiresAt: string;
  reason: string | null;
  anchor: string | null;
  tradeIds: string[];
};

export function planInput(kind: PlanKind, form: FormData): Spec {
  const value = (key: string) => String(form.get(key) ?? "").trim();
  const numeric = (key: string) => Number(value(key));
  const legs = form.getAll("symbol").map((symbol, i): Leg => {
    const action = value("action" + i);
    if (!["buy", "sell", "buy_reduce", "sell_reduce"].includes(action))
      throw new Error("Choose a side");
    return {
      symbol: String(symbol).trim(),
      side: action.startsWith("buy") ? "buy" : "sell",
      reduce: action.endsWith("_reduce"),
      usd: numeric("usd" + i),
    };
  });
  const common = { kind, legs, durationMinutes: numeric("durationMinutes") };
  switch (kind) {
    case "iceberg":
      return {
        ...common,
        count: numeric("count"),
        intervalSeconds: numeric("intervalSeconds"),
        limit: numeric("limit"),
      };
    case "copy":
      return { ...common, count: numeric("count"), leader: value("leader") };
    case "trailing":
      return { ...common, trailPct: numeric("trailPct") };
    case "conditional":
      return {
        ...common,
        conditions: form.getAll("asset").map((symbol, i) => ({
          symbol: String(symbol).trim(),
          direction: value("direction" + i) === "above" ? "above" : "below",
          price: numeric("price" + i),
        })),
      };
    case "multi_leg":
      return common;
  }
}

function validSpec(s: Spec) {
  if (
    !s ||
    !Array.isArray(s.legs) ||
    !Number.isInteger(s.durationMinutes) ||
    s.durationMinutes < 5 ||
    s.durationMinutes > 1440 ||
    !s.legs.every(
      (l) =>
        typeof l.symbol === "string" &&
        l.symbol.trim() &&
        ["buy", "sell"].includes(l.side) &&
        typeof l.reduce === "boolean" &&
        Number.isFinite(l.usd) &&
        l.usd >= 11 &&
        l.usd <= 100,
    )
  )
    return false;
  if (s.kind === "multi_leg") return s.legs.length >= 2 && s.legs.length <= 5;
  if (s.legs.length !== 1) return false;
  const { count = 0, intervalSeconds = 0, limit = 0, trailPct = 0, conditions = [] } = s;
  switch (s.kind) {
    case "iceberg":
      return (
        Number.isInteger(count) &&
        count >= 2 &&
        count <= 10 &&
        Number.isFinite(limit) &&
        limit > 0 &&
        Number.isInteger(intervalSeconds) &&
        intervalSeconds >= 10 &&
        intervalSeconds <= 3600 &&
        intervalSeconds * (count - 1) < s.durationMinutes * 60
      );
    case "copy":
      return (
        !s.legs[0].reduce &&
        Number.isInteger(count) &&
        count >= 1 &&
        count <= 10 &&
        /^0x[\da-fA-F]{40}$/.test(s.leader ?? "")
      );
    case "trailing":
      return s.legs[0].reduce && Number.isFinite(trailPct) && trailPct >= 0.1 && trailPct <= 50;
    case "conditional":
      return (
        Array.isArray(conditions) &&
        conditions.length >= 2 &&
        conditions.length <= 5 &&
        conditions.every(
          (c) =>
            typeof c.symbol === "string" &&
            c.symbol.trim() &&
            ["above", "below"].includes(c.direction) &&
            Number.isFinite(c.price) &&
            c.price > 0,
        )
      );
    default:
      return false;
  }
}

function checked(plan: AdvancedPlan) {
  if (
    !plan?.id ||
    !Number.isInteger(plan.revision) ||
    plan.revision < 1 ||
    !/^0x[\da-fA-F]{40}$/.test(plan.address) ||
    !(plan.agentId === null || typeof plan.agentId === "string") ||
    !Number.isFinite(Date.parse(plan.expiresAt)) ||
    !validSpec(plan.spec) ||
    !Array.isArray(plan.tradeIds) ||
    !plan.tradeIds.every((id) => typeof id === "string") ||
    !Number.isInteger(plan.completed) ||
    !Number.isInteger(plan.total)
  )
    throw new Error("Invalid plan");
  // Compare integer cents. A partial or inconsistent review must never be actionable.
  const repeats = plan.spec.kind === "iceberg" || plan.spec.kind === "copy" ? plan.spec.count! : 1;
  const cents = plan.spec.legs.reduce((sum, leg) => sum + Math.round(leg.usd * 100), 0);
  if (
    plan.total !== repeats * plan.spec.legs.length ||
    Number(plan.budgetUsd) !== (cents * repeats) / 100
  )
    throw new Error("Invalid budget");
  return plan;
}

export async function listPlans() {
  const { items } = await research<{ items: AdvancedPlan[] }>("advanced/list");
  return items.map(checked);
}

export function sameBinding(plan: AdvancedPlan, binding: Binding) {
  return (
    plan.address.toLowerCase() === binding.address.toLowerCase() &&
    !changedAgent(plan, binding.agentId)
  );
}

export async function previewPlan(spec: Spec, binding: Binding) {
  if (!validSpec(spec)) throw new Error("Invalid plan");
  const plan = checked(
    await research<AdvancedPlan>("advanced/preview", "POST", { ...spec, ...binding }),
  );
  if (
    !["review", "active", "executing"].includes(plan.state) ||
    plan.spec.kind !== spec.kind ||
    !sameBinding(plan, binding)
  )
    throw new Error("Unverified preview");
  return plan;
}

export async function decidePlan(
  plan: AdvancedPlan,
  action: "confirm" | "cancel",
  binding: Binding,
) {
  checked(plan);
  if (
    action === "confirm" &&
    (plan.state !== "review" ||
      !sameBinding(plan, binding) ||
      Date.parse(plan.expiresAt) <= Date.now())
  )
    throw new Error("Stale review");
  if (action === "cancel" && !["review", "active"].includes(plan.state))
    throw new Error("Busy plan");
  const { id, revision } = plan;
  const next = checked(
    await research<AdvancedPlan>("advanced/" + action, "POST", { id, revision }),
  );
  if (
    next.state !== (action === "confirm" ? "active" : "cancelled") ||
    next.id !== id ||
    !sameBinding(next, plan) ||
    next.revision <= revision
  )
    throw new Error("Unverified decision");
  return next;
}
