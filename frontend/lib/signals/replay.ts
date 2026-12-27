import type { WorkItem } from "../api/operations";

const contracts = "Fixed contract quantity";
const usd = "Fixed USD size";
const touches = "Touches only. A reduce-only order needs a real position, so no P&L.";

// A legacy server can return a dollar-sized simulation for a contract-sized request.
// Never relabel its P&L as a quantity-based result.
export function replayAssumption(
  spec: WorkItem["spec"],
  assumption: string,
  tr: (en: string, zh: string) => string,
) {
  if (
    spec.quantity != null &&
    (assumption.includes(usd) || !(assumption.includes(contracts) || assumption.includes(touches)))
  )
    return null;
  if (spec.usd != null && assumption.includes(contracts)) return null;
  const zh = assumption
    .replace(
      "Simulation only. One touch per UTC day. Incomplete days excluded.",
      "仅模拟，每个 UTC 日最多计一次触及，排除数据不完整的日期。",
    )
    .replace(contracts, "按固定合约数量")
    .replace(usd, "按固定美元金额")
    .replace(
      " at the threshold, or at a 4h open that gapped past it. Exit at the UTC close.",
      "在阈值处入场。若 4 小时 K 线跳空越过阈值，则按该根 K 线开盘价入场。于 UTC 当日收盘退出。",
    )
    .replace(" No fees, funding, leverage or slippage.", "不计手续费、资金费、杠杆或滑点。")
    .replace(" No fees, funding or slippage.", "不计手续费、资金费或滑点。")
    .replace(touches, "仅统计触及次数。仅减仓订单需要实际持仓，因此不计算盈亏。");
  return tr(assumption, zh);
}
