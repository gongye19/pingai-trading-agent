import type { Trade, WorkItem } from "../api/operations";

type Translate = (en: string, zh: string) => string;

// Only a verified operations snapshot can say that an account is unbound.
export function reviewConnection(ops: {
  enabled: boolean; loading: boolean; offline: boolean; researchOnly?: boolean;
  address?: string | null; signing: boolean;
}) {
  if (ops.loading) return "checking";
  if (!ops.enabled || ops.offline || ops.researchOnly) return "unknown";
  if (ops.address === null && ops.signing === false) return "unbound";
  if (!ops.address || !/^0x[0-9a-f]{40}$/i.test(ops.address) || typeof ops.signing !== "boolean")
    return "unknown";
  return ops.signing ? "signed" : "readonly";
}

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
export function reviewWalletIssue(
  reviewed: string | null | undefined,
  current: string | null | undefined,
  tr: Translate,
) {
  if (!current)
    return tr(
      "No Testnet wallet connected. Connect it, then request a new review.",
      "尚未连接测试网钱包。请先连接，再重新发起复核。",
    );
  if (!reviewed)
    return tr(
      "This request was created without a wallet. Decline and request a new review.",
      "创建请求时未绑定钱包，请拒绝后重新发起复核。",
    );
  if (reviewed.toLowerCase() !== current.toLowerCase())
    return tr(
      "The bound wallet changed. Decline and ask again.",
      "绑定钱包已变更，请拒绝后重新发起。",
    );
}

export function changedAgent(
  spec: { agentId?: string | null },
  current: string | null | undefined,
) {
  return (spec.agentId ?? null) !== (current ?? null);
}

type TradeSpec = Trade["spec"];

export function tradeSymbol(s: TradeSpec) {
  if (s.market !== "spot" || !s.base || !s.quote) return s.symbol;
  const pair = s.base + "/" + s.quote;
  return pair === s.symbol ? pair : pair + " (" + s.symbol + ")";
}

export function tradeLabel(s: TradeSpec, tr: Translate) {
  if (s.action === "cancel_all")
    return tr("Cancel all open orders", "撤销全部挂单") + " · " + s.quantity;
  if (s.action === "leverage")
    return (
      tr("Set leverage", "设置杠杆") +
      " " +
      s.leverage +
      "x · " +
      (s.cross ? tr("cross", "全仓") : tr("isolated", "逐仓"))
    );
  const spot = s.market === "spot";
  const market = spot ? tr("Spot", "现货") : tr("Perpetual", "永续");
  if (s.action === "cancel") {
    const side =
      s.side === "B" || s.side === "buy"
        ? tr("Buy", "买入")
        : s.side === "A" || s.side === "sell"
          ? tr("Sell", "卖出")
          : "";
    return [market, tr("Cancel order", "撤单") + " #" + s.oid, side].filter(Boolean).join(" · ");
  }
  if (s.action === "twap_cancel")
    return market + tr(" · Cancel TWAP", " · 撤销 TWAP") + (s.twapId ? " #" + s.twapId : "");
  if (s.action === "modify") return market + tr(" · Modify order", " · 改单") + " #" + s.oid;
  if (s.trigger)
    return (
      (s.tpsl === "tp" ? tr("Take-profit", "止盈") : tr("Stop-loss", "止损")) + " @ " + s.trigger
    );
  if (s.close) return tr("Close position", "平仓");
  const side = s.side === "buy" ? tr("Buy", "买入") : s.side === "sell" ? tr("Sell", "卖出") : "";
  return [
    market,
    side,
    !spot &&
      s.leverage != null &&
      typeof s.cross === "boolean" &&
      s.leverage + "× " + (s.cross ? tr("Cross", "全仓") : tr("Isolated", "逐仓")),
    !spot && s.reduceOnly && tr("Reduce only", "只减仓"),
    !spot && s.reduceOnly === false && s.side === "sell" && tr("Can open short", "可开空"),
    s.action === "twap" && "TWAP",
    s.tif === "Alo" && tr("Post-only", "只挂单"),
  ]
    .filter(Boolean)
    .join(" · ");
}

export function tradeSize(s: TradeSpec) {
  if (!["order", "modify", "twap", "cancel"].includes(s.action)) return "";
  // Preserve the reviewed decimals. A TWAP estimate is not an execution price.
  return [
    s.quantity && s.quantity + " " + (s.market === "spot" && s.base ? s.base : s.symbol),
    s.action !== "twap" && s.price && "× $" + s.price,
    s.notional && "≈ $" + s.notional,
  ]
    .filter(Boolean)
    .join(" ");
}

export function tradeTerms(s: TradeSpec, tr: Translate) {
  if (s.action === "twap_cancel")
    return tr(
      "Stops remaining slices only. Earlier fills stand.",
      "只停止后续分单，不撤回已有成交。",
    );
  if (s.action === "twap") {
    return [
      s.minutes != null && s.minutes + tr(" min", " 分钟"),
      s.randomize === true
        ? tr("Randomized", "随机分单")
        : s.randomize === false && tr("Not randomized", "不随机分单"),
      tr(
        "Orders execute in slices. Prices and fills may vary.",
        "分批下单，成交价格与数量可能变化。",
      ),
    ]
      .filter(Boolean)
      .join(" · ");
  }
  if (s.tif === "Alo")
    return tr(
      "Post-only limit (Alo). Cancel if immediately marketable.",
      "只挂单限价（Alo），若会立即成交则取消。",
    );
  if (s.tif === "Ioc")
    return tr(
      "IOC · Try to fill immediately at the displayed protection price or better. Cancel the remainder.",
      "IOC · 按所示保护价或更优价格立即尝试成交，未成交部分自动取消。",
    );
  if (s.tif === "Trigger")
    return tr("Market order when the mark crosses the trigger", "标记价格触及时提交市价单");
  if (s.tif === "Gtc") return tr("Limit (GTC)", "限价（GTC）");
  return s.tif ?? "";
}

export function tradeReceipt({ spec: s, result: r, state }: Trade, tr: Translate) {
  if (state === "review") return "";
  const twap = s.action === "twap" || s.action === "twap_cancel";
  return [
    r.twapId && r.twapId !== s.twapId && "TWAP #" + r.twapId,
    r.oid != null && "#" + r.oid,
    r.count != null && r.count + tr(" cancelled", " 笔已撤"),
    state === "unknown" && tr("Check the receipt. Do not resubmit.", "请核对回执，勿重复提交。"),
    s.action === "twap" &&
      (Number(r.totalSz) > 0 || state === "twap_active" || state === "filled") &&
      fillNotice(r, tr),
    twap &&
      (state === "cancelled" || state === "canceled") &&
      tr("Earlier fills stand.", "已有成交不受影响。"),
    (s.action === "order" || s.action === "modify") && fillNotice(r, tr),
    r.reason,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function canCheckReceipt({ spec, state, result }: Trade) {
  if (spec.action === "twap_cancel") return false;
  if (spec.action === "twap")
    return (
      (state === "twap_active" || state === "unknown") &&
      typeof result.twapId === "string" &&
      /^[1-9]\d*$/.test(result.twapId)
    );
  return (
    ["unknown", "resting", "open", "partial", "triggered"].includes(state) ||
    (state === "filled" && !result.fills)
  );
}

export function incompleteTrade(s: TradeSpec) {
  if (s.market === "spot" && s.reduceOnly) return true;
  const side = s.side === "buy" || s.side === "sell";
  if (s.market === "spot" && s.action === "cancel") return !s.symbol || !s.oid;
  if (s.action === "twap_cancel")
    return !s.symbol || typeof s.twapId !== "string" || !/^[1-9]\d*$/.test(s.twapId);
  if (s.action === "twap")
    return (
      !s.symbol ||
      !s.quantity ||
      !s.notional ||
      !side ||
      typeof s.randomize !== "boolean" ||
      s.minutes == null ||
      !Number.isInteger(s.minutes) ||
      s.minutes < 5 ||
      s.minutes > 1440
    );
  if (s.action === "order" && (s.market === "spot" || s.tif === "Alo"))
    return (
      !s.symbol || !side || !s.quantity || !s.price || !["Gtc", "Ioc", "Alo"].includes(s.tif ?? "")
    );
  return false;
}
