import {
  orderTerms,
  triggerNotice,
  reviewableCondition,
} from "../../lib/signals/conditional-order";
import { ReviewConnection, cannotActivate } from "../accounts/wallet-access";
import { reviewBlock } from "../../lib/strategies/strategy-board";
import { intervalLabel } from "../../lib/chat/alert-form";
import { ShieldCheck } from "lucide-react";
import { tradeLabel, type Trade, type WorkItem } from "../../lib/api/operations";
import type { Approval } from "../../lib/api/research";
import {
  changedAgent,
  executionNotice,
  reviewConnection,
  reviewWalletIssue,
  hasExecutionMode,
  incompleteTrade,
  tradeSize,
  tradeSymbol,
  tradeTerms,
} from "../../lib/accounts/execution";
import { PublicationAccount, useOps } from "../operations/operations";
import { useText } from "../shared/language";

// The parent verifies the record state and revision against this turn before rendering.
export function ApprovalCard({
  approval,
  busy,
  decide,
}: {
  approval: Approval;
  busy: boolean;
  decide: (approve: boolean) => void;
}) {
  const tr = useText(),
    ops = useOps(),
    { items, trades, signing, address, offline, loading, agentId } = ops;
  const connection = reviewConnection(ops);
  const verified = connection !== "unknown" && connection !== "checking";
  const item = [...items, ...trades].find((x) => x.id === approval.id && x.kind === approval.kind);
  if (!item) return null;
  const trade = item.kind === "trade" ? item : undefined;
  const needsWallet = !!trade || (item.kind === "alert" && !!item.spec.side);
  const walletIssue = needsWallet && verified
    ? reviewWalletIssue(item.kind === "trade" ? item.address : item.spec.account, address, tr)
    : undefined;
  const replaced =
    needsWallet && verified && !walletIssue && changedAgent(item.spec, agentId);
  const invalidAlert = item.kind === "alert" && !reviewableCondition(item.spec);
  const title =
    item.kind === "strategy"
      ? tr("Publish this strategy?", "确认发布策略？")
      : item.kind === "alert"
        ? tr("Start conditional tracking?", "启动带单跟踪？")
        : tr("Approve this Testnet request?", "批准这个 Testnet 请求？");
  return (
    <section className="op-card card approval-dialog" aria-label={title}>
      <div className="approval-heading">
        <ShieldCheck size={18} aria-hidden />
        <strong>{title}</strong>
      </div>
      {item.kind === "trade" ? <TradeLines trade={item} /> : <WorkLines item={item} />}
      {item.kind === "strategy" && <PublicationAccount spec={item.spec} />}
      {needsWallet && <ReviewConnection />}
      {trade && (
        <small>
          <ShieldCheck size={14} />
          {tr(
            "Hyperliquid Testnet only. Orders are checked again on approval.",
            "仅限 Hyperliquid Testnet。批准时会再次核验订单。",
          )}
        </small>
      )}
      {(invalidAlert || (trade && incompleteTrade(trade.spec))) && (
        <p role="alert">
          {tr(
            "Incomplete order details. Decline and request a new review.",
            "订单信息不完整，请拒绝后重新复核。",
          )}
        </p>
      )}
      {needsWallet && verified && !walletIssue && !replaced && !signing && (
        <p role="alert">{tr("Testnet signing is disabled.", "测试网签名未启用。")}</p>
      )}
      {replaced && (
        <p role="alert">
          {tr(
            "Signing authority changed. Decline and request a new review.",
            "签名授权已变更，请拒绝后重新复核。",
          )}
        </p>
      )}
      {walletIssue && <p role="alert">{walletIssue}</p>}
      <div className="actions">
        <button type="button" className="secondary" disabled={busy} onClick={() => decide(false)}>
          {tr("Decline", "拒绝")}
        </button>
        <button
          type="button"
          className="primary"
          disabled={
            busy ||
            (!verified && (needsWallet || (item.kind === "strategy" && item.spec.executionMode === "testnet"))) ||
            offline ||
            loading ||
            (item.kind === "trade"
              ? !signing || incompleteTrade(item.spec)
              : cannotActivate(item, address, signing, agentId)) ||
            invalidAlert ||
            !!walletIssue ||
            !!replaced ||
            (item.kind === "strategy" &&
              (offline ||
                loading ||
                !!reviewBlock(item.spec, address, tr, agentId) ||
                !hasExecutionMode(item.spec)))
          }
          onClick={() => decide(true)}
        >
          {item.kind === "alert" ? tr("Approve tracking", "批准跟踪") : tr("Approve", "批准")}
        </button>
      </div>
    </section>
  );
}

function TradeLines({ trade }: { trade: Trade }) {
  const tr = useText(),
    s = trade.spec,
    size = tradeSize(s),
    terms = tradeTerms(s, tr);
  return (
    <dl className="approval-lines">
      <dt>{tr("Request", "请求")}</dt>
      <dd>
        {tradeSymbol(s) || tr("All markets", "全部市场")} · {tradeLabel(s, tr)}
      </dd>
      {s.asset != null && (
        <>
          <dt>{tr("Asset ID", "资产编号")}</dt>
          <dd>{s.asset}</dd>
        </>
      )}
      {s.side && (s.action === "modify" || s.trigger || s.close) && (
        <>
          <dt>{tr("Side", "方向")}</dt>
          <dd>
            {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")}
            {s.reduceOnly && " · " + tr("Reduce only", "只减仓")}
          </dd>
        </>
      )}
      {size && (
        <>
          <dt>{tr("Size", "数量")}</dt>
          <dd>{size}</dd>
        </>
      )}
      {terms && (
        <>
          <dt>{tr("Execution", "执行方式")}</dt>
          <dd>{terms}</dd>
        </>
      )}
      {s.action === "cancel_all" && (
        <>
          <dt>{tr("Orders", "挂单")}</dt>
          <dd>{s.orders?.map((o) => o.coin + " #" + o.oid).join(", ")}</dd>
        </>
      )}
      {trade.expires && (
        <>
          <dt>{tr("Valid until", "有效期至")}</dt>
          <dd>{new Date(trade.expires).toLocaleString()}</dd>
        </>
      )}
      <dt>{tr("Wallet at review", "复核时的钱包")}</dt>
      <dd>{trade.address}</dd>
    </dl>
  );
}

function WorkLines({ item }: { item: WorkItem }) {
  const tr = useText(),
    { address, agentId } = useOps(),
    s = item.spec;
  if (item.kind === "strategy")
    return (
      <dl className="approval-lines">
        <dt>{tr("Strategy", "策略")}</dt>
        <dd>
          {s.name} · {s.symbol}
        </dd>
        <dt>{tr("Rule", "规则")}</dt>
        <dd>
          {s.condition} · {tr("hold", "持有")} {s.hold} {tr("sessions", "个交易日")}
        </dd>
        <dt>{tr("Limits", "额度")}</dt>
        <dd>
          ${s.amount} {tr("per order", "每笔")} · ${s.capital} {tr("in total", "总额")}
        </dd>
        <dt>{tr("Execution mode", "执行模式")}</dt>
        <dd>
          {reviewBlock(s, address, tr, agentId)
            ? tr("Testnet · Approval blocked", "Testnet · 无法批准")
            : executionNotice(s.executionMode, tr, s.account)}
        </dd>
      </dl>
    );
  return (
    <dl className="approval-lines">
      <dt>{tr("Market", "市场")}</dt>
      <dd>{tr("Hyperliquid Testnet · Perpetual", "Hyperliquid Testnet · 永续合约")}</dd>
      <dt>{tr("Mid price", "中间价")}</dt>
      <dd>
        {s.symbol} {s.direction === "above" ? "≥" : s.direction === "below" ? "≤" : "—"}{" "}
        {s.threshold == null
          ? "—"
          : s.basis === "utc_open"
            ? (s.direction === "above" ? "+" : "−") +
              s.threshold +
              "% " +
              tr("from the UTC open", "相对 UTC 开盘")
            : "$" + s.threshold}
      </dd>
      <dt>{tr("On trigger", "触发后")}</dt>
      <dd>{orderTerms(s, tr)}</dd>
      {s.interval && (
        <>
          <dt>{tr("Check interval", "检查间隔")}</dt>
          <dd>{intervalLabel(s.interval, tr)}</dd>
        </>
      )}
      <dt>{tr("Duration", "有效期")}</dt>
      <dd>
        {s.lasts === "today"
          ? tr("End of today (UTC)", "今天结束（UTC）")
          : s.lasts === "7d"
            ? tr("7 days", "7 天")
            : s.lasts === "30d"
              ? tr("30 days", "30 天")
              : s.lasts === "24h"
                ? tr("24 hours", "24 小时")
                : (s.lasts ??
                  (s.quantity != null || s.leverage != null
                    ? "—"
                    : tr("Until you cancel it", "直到你取消")))}
      </dd>
      <dt>{tr("Wallet at review", "复核时的钱包")}</dt>
      <dd>{s.account ?? "—"}</dd>
      <dt>{tr("Approval", "批准后")}</dt>
      <dd>{tr("Start monitoring only. No order now.", "仅启动监控，不立即下单。")}</dd>
      {reviewableCondition(s) && (
        <>
          <dt>{tr("Execution", "执行方式")}</dt>
          <dd>
            {triggerNotice(s, tr)} {tr("Price guard 0.5%.", "价格保护 0.5%。")}
          </dd>
        </>
      )}
    </dl>
  );
}
