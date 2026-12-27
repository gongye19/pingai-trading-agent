import type { Trade, WorkItem } from "../api/operations";

type Translate = (en: string, zh: string) => string;

export function executionNotice(
  mode: WorkItem["spec"]["executionMode"],
  tr: Translate,
  account?: string | null,
) {
  if (mode === "simulation")
    return tr("Simulation only · No exchange orders", "仅模拟跟踪 · 不向交易所下单");
  if (mode === "testnet" && account === null)
    return tr(
      "Testnet · No account at review · Observation only, no orders",
      "Testnet · 复核时未绑定账户，仅观察，不会送单",
    );
  if (mode === "testnet")
    return tr(
      "Testnet · Eligible signals can submit orders automatically with signing enabled",
      "Testnet · 启用签名后，符合条件的信号可自动送单",
    );
  return tr("Execution mode unverified · Check before continuing", "执行模式未核实 · 请先核对");
}

const recordStates: Record<string, [string, string]> = {
  active: ["Running", "运行中"],
  running_in_background: ["Running in background", "后台运行中"],
  already_running: ["Already running", "已在运行"],
  backtest_running_in_experiments: ["Backtest running in Experiments", "实验中正在回测"],
  twap_active: ["TWAP accepted", "TWAP 已受理"],
  draft: ["Draft", "草稿"],
  paused: ["Paused", "已暂停"],
  completed: ["Completed", "已完成"],
  failed: ["Failed", "失败"],
  approved: ["Approved", "已批准"],
  declined: ["Declined", "已拒绝"],
  submitted: ["Submitted", "已提交"],
  review: ["Review", "待确认"],
  submitting: ["Submitting", "提交中"],
  unknownOid: ["Order ID not found", "未查到订单号"],
  unknown: ["Awaiting receipt", "待核对回执"],
  resting: ["Resting", "挂单中"],
  open: ["Resting", "挂单中"],
  partial: ["Partially filled", "部分成交"],
  filled: ["Filled", "已成交"],
  cancel_incomplete: ["Cancellation incomplete", "未全部撤销"],
  cancelled: ["Cancelled", "已取消"],
  canceled: ["Cancelled", "已取消"],
  rejected: ["Rejected", "已拒绝"],
  expired: ["Expired", "已过期"],
  applied: ["Applied", "已生效"],
  triggered: ["Triggered", "已触发"],
};

export function receiptState(state: string, tr: Translate) {
  return Object.hasOwn(recordStates, state) ? tr(...recordStates[state]) : state;
}

export function hasExecutionMode(spec: WorkItem["spec"]) {
  return spec.executionMode === "simulation" || spec.executionMode === "testnet";
}

export function fillNotice(result: Trade["result"], tr: Translate) {
  const size = Number(result.totalSz);
  if (!Number.isFinite(size) || size <= 0) return tr("No confirmed fills", "暂无已核实成交");
  return (
    tr("Filled size", "已成交数量") +
    " " +
    result.totalSz +
    (result.avgPx ? " @ " + result.avgPx : "")
  );
}

// A renewed delegation, even for the same account, needs a new approval.
// Missing IDs on both sides preserve the existing manual signer contract.
export function changedAgent(
  spec: { agentId?: string | null },
  current: string | null | undefined,
) {
  return (spec.agentId ?? null) !== (current ?? null);
}
