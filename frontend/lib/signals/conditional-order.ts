import type { WorkItem, WorkEvent, Trade } from "../api/operations";

type Spec = WorkItem["spec"];
type Translate = (en: string, zh: string) => string;

// Keep the server's decimal string intact. The trigger price is never a position size.
export function validOrderTerms(s: Spec) {
  const size =
    s.quantity != null
      ? s.usd == null &&
        typeof s.quantity === "string" &&
        /^\d+(?:\.\d+)?$/.test(s.quantity) &&
        /[1-9]/.test(s.quantity)
      : typeof s.usd === "number" && Number.isFinite(s.usd) && s.usd > 0;
  const margin =
    (s.leverage == null && s.cross == null) ||
    (typeof s.leverage === "number" &&
      Number.isInteger(s.leverage) &&
      s.leverage >= 1 &&
      s.leverage <= 50 &&
      typeof s.cross === "boolean");
  return !!s.symbol && (s.side === "buy" || s.side === "sell") && size && margin;
}

export function reviewableCondition(s: Spec) {
  return (
    validOrderTerms(s) &&
    (s.direction === "above" || s.direction === "below") &&
    (s.basis === "price" || s.basis === "utc_open" || s.basis == null) &&
    typeof s.threshold === "number" &&
    Number.isFinite(s.threshold) &&
    s.threshold > 0 &&
    typeof s.interval === "number" &&
    Number.isInteger(s.interval) &&
    s.interval > 0 &&
    (s.lasts != null || (s.quantity == null && s.leverage == null))
  );
}

export function orderTerms(s: Spec, tr: Translate) {
  if (!validOrderTerms(s)) return tr("Incomplete order terms", "订单参数不完整");
  const side = s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出");
  const size = s.quantity != null ? s.quantity + " " + s.symbol : "$" + s.usd;
  const margin =
    s.leverage && s.leverage + "× " + (s.cross ? tr("Cross", "全仓") : tr("Isolated", "逐仓"));
  const reduce = (s.reduce ?? s.side === "sell") && tr("Reduce only", "仅减仓");
  return [side + " " + size, margin, reduce].filter(Boolean).join(" · ");
}

export function triggerNotice(s: Spec, tr: Translate) {
  return s.leverage != null
    ? tr(
        "On trigger, set and verify leverage and margin mode before one signed market order attempt. No further approval.",
        "触发时先设置并核实杠杆和保证金模式，再尝试一次签名市价下单，无需再次批准。",
      )
    : tr(
        "One signed market order attempt on trigger. No further approval.",
        "触发时尝试一次签名市价下单，无需再次批准。",
      );
}

// Historical fills belong to the receipt (totalSz), never to the requested quantity.
// Earlier events can omit the size. Only the same request's immutable draft can supply it.
export function eventOrderSize(event: WorkEvent, tr: Translate, trades: Trade[] = []) {
  if (event.kind !== "trade" && event.kind !== "alert") return "";
  const d = event.detail;
  const draft =
    event.kind === "trade"
      ? trades.find(
          (t) =>
            t.id === event.ref &&
            t.spec.action === "order" &&
            (d.quantity == null || t.spec.quantity === d.quantity) &&
            (!d.symbol || t.spec.symbol === d.symbol),
        )?.spec
      : undefined;
  const quantity = d.quantity ?? draft?.quantity;
  if (quantity == null) return "";
  const margin = d.leverage == null && d.cross == null ? draft : d;
  return [
    tr("Order size ", "委托数量 ") + quantity,
    margin?.leverage &&
      typeof margin.cross === "boolean" &&
      margin.leverage + "× " + (margin.cross ? tr("Cross", "全仓") : tr("Isolated", "逐仓")),
  ]
    .filter(Boolean)
    .join(" · ");
}

// Only the order matched to this trigger can establish execution. The alert's
// lifecycle, the leverage change and the recent event feed are independent.
export function trackingExecution(item: WorkItem) {
  const order = item.execution;
  if (!order?.id || order.state === "applied") return;
  const { totalSz, avgPx, oid, reason } = order.result;
  const filledSize =
    totalSz && Number.isFinite(Number(totalSz)) && Number(totalSz) > 0 ? totalSz : undefined;
  const missingSize = !filledSize && (order.state === "filled" || order.state === "partial");
  return {
    id: order.id,
    state: missingSize ? "unknown" : order.state,
    filledSize,
    average: filledSize && avgPx && Number(avgPx) > 0 ? avgPx : undefined,
    oid,
    reason,
  };
}

// Older snapshots omit execution entirely. Only an explicit null rules out an order.
export function noOrderYet(item: WorkItem) {
  return (
    item.execution === null &&
    (item.state === "active" || item.state === "paused") &&
    (!("hit" in item.result) || item.result.hit === false)
  );
}
