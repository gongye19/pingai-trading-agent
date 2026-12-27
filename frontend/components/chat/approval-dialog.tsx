import { AccessLink, cannotActivate } from "../accounts/wallet-access";
import { reviewBlock } from "../../lib/strategies/strategy-board";
import { ShieldCheck } from "lucide-react";
import { tradeLabel, type Trade, type WorkItem } from "../../lib/api/operations";
import type { Approval } from "../../lib/api/research";
import {
  changedAgent,
  executionNotice,
  hasExecutionMode,
  incompleteTrade,
  tradeSize,
  tradeSymbol,
  tradeTerms,
} from "../../lib/accounts/execution";
import { AlertHistory } from "../signals/alert-history";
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
    { items, trades, signing, address, offline, loading, agentId } = useOps();
  const item = [...items, ...trades].find((x) => x.id === approval.id && x.kind === approval.kind);
  if (!item) return null;
  const trade = item.kind === "trade" ? item : undefined;
  const mismatch = trade
    ? !trade.address || trade.address !== address
    : item.kind === "alert" && (!item.spec.account || item.spec.account !== address);
  const replaced =
    (trade || (item.kind === "alert" && item.spec.side)) && changedAgent(item.spec, agentId);
  const title =
    item.kind === "strategy"
      ? tr("Publish this strategy?", "确认发布策略？")
      : tr("Approve this Testnet request?", "批准这个 Testnet 请求？");
  return (
    <section className="op-card card approval-dialog" aria-label={title}>
      <strong>{title}</strong>
      {item.kind === "trade" ? <TradeLines trade={item} /> : <WorkLines item={item} />}
      {item.kind === "strategy" && <PublicationAccount spec={item.spec} />}
      {item.kind === "alert" && <AlertHistory key={item.id} item={item} />}
      {(trade || item.kind === "alert") && <AccessLink need="signing" />}
      {trade && (
        <small>
          <ShieldCheck size={14} />
          {tr(
            "Hyperliquid Testnet only. Orders are checked again on approval.",
            "仅限 Hyperliquid Testnet。批准时会再次核验订单。",
          )}
        </small>
      )}
      {trade && incompleteTrade(trade.spec) && (
        <p role="alert">
          {tr(
            "Incomplete order details. Decline and request a new review.",
            "订单信息不完整，请拒绝后重新复核。",
          )}
        </p>
      )}
      {trade && !signing && (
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
      {mismatch && (
        <p role="alert">
          {tr(
            "The bound wallet changed. Decline and ask again.",
            "绑定钱包已变更，请拒绝后重新发起。",
          )}
        </p>
      )}
      <div className="actions">
        <button type="button" className="secondary" disabled={busy} onClick={() => decide(false)}>
          {tr("Decline", "拒绝")}
        </button>
        <button
          type="button"
          className="primary"
          disabled={
            busy ||
            offline ||
            loading ||
            (item.kind === "trade"
              ? !signing || incompleteTrade(item.spec)
              : cannotActivate(item, address, signing, agentId)) ||
            mismatch ||
            !!replaced ||
            (item.kind === "strategy" &&
              (offline ||
                loading ||
                !!reviewBlock(item.spec, address, tr, agentId) ||
                !hasExecutionMode(item.spec)))
          }
          onClick={() => decide(true)}
        >
          {tr("Approve", "批准")}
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
      <dt>{tr("Wallet", "钱包")}</dt>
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
      <dt>{tr("When", "条件")}</dt>
      <dd>
        {s.symbol} {s.direction === "above" ? "≥" : "≤"}{" "}
        {s.basis === "utc_open"
          ? (s.direction === "above" ? "+" : "−") +
            s.threshold +
            "% " +
            tr("from the UTC open", "相对 UTC 开盘")
          : "$" + s.threshold}
      </dd>
      <dt>{tr("Then", "执行")}</dt>
      <dd>
        {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${s.usd}{" "}
        {(s.reduce ?? s.side === "sell") && tr("· Reduce only ", "· 仅减仓 ")}
        {tr(
          "· One Testnet market order attempt with signing and a 0.5% guard",
          "· 需启用签名，在 Testnet 尝试一次市价下单，偏离不超过 0.5%",
        )}
      </dd>
      {s.interval && (
        <>
          <dt>{tr("Check interval", "检查间隔")}</dt>
          <dd>
            {s.interval} {tr("seconds", "秒")}
          </dd>
        </>
      )}
      <dt>{tr("Until", "有效期")}</dt>
      <dd>
        {s.lasts === "today"
          ? tr("End of today (UTC)", "今天结束（UTC）")
          : (s.lasts ?? tr("Until you cancel it", "直到你取消"))}
      </dd>
    </dl>
  );
}
