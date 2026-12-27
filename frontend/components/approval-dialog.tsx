import { useEffect } from "react";
import { ShieldCheck } from "lucide-react";
import { tradeLabel, type Trade, type WorkItem } from "../lib/operations";
import type { Approval } from "../lib/research";
import { executionNotice, hasExecutionMode } from "../lib/execution";
import { AlertHistory } from "./alert-history";
import { useOps } from "./operations";
import { useText } from "./language";
import { Sheet } from "./panels";

// The agent run is paused on this request. Nothing is sent or armed until the person
// approves here; declining tells the agent nothing was sent. Escape only hides it, and
// focus starts on Close so a stray Enter cannot approve a trade.
export function ApprovalDialog({
  approval,
  busy,
  decide,
  close,
}: {
  approval: Approval;
  busy: boolean;
  decide: (approve: boolean) => void;
  close: () => void;
}) {
  const tr = useText(),
    { items, trades, signing, address, refresh } = useOps();
  const item = [...items, ...trades].find((x) => x.id === approval.id);
  useEffect(() => {
    if (!item) void refresh();
  }, [item, refresh]);
  const trade = item?.kind === "trade" ? (item as Trade) : undefined;
  const work = item && item.kind !== "trade" ? (item as WorkItem) : undefined;
  const strategy = work?.kind === "strategy";
  const title =
    approval.kind === "strategy"
      ? tr("Publish this strategy?", "确认发布策略？")
      : tr("Approve this Testnet request?", "批准这个 Testnet 请求？");
  return (
    <Sheet center title={title} close={close}>
      <div className="sheet-body stack approval-dialog">
        {!item && <p>{tr("Loading the exact request…", "正在读取请求详情…")}</p>}
        {trade && <TradeLines trade={trade} />}
        {work && <WorkLines item={work} />}
        {work?.kind === "alert" && <AlertHistory key={work.id} item={work} />}
        {trade && !signing && (
          <p role="alert">
            {tr(
              "Testnet signing is not enabled for this account, so the exchange will refuse it.",
              "此账户未启用 Testnet 签名，交易所会拒绝该请求。",
            )}
          </p>
        )}
        {trade && address && trade.address !== address && (
          <p role="alert">
            {tr(
              "The bound wallet changed. Decline and ask again.",
              "绑定钱包已变更，请拒绝后重新发起。",
            )}
          </p>
        )}
        {trade && (
          <small>
            <ShieldCheck size={14} />{" "}
            {tr(
              "Hyperliquid Testnet only, never real money. The request is checked again against the live market when you approve.",
              "仅限 Hyperliquid Testnet，不涉及真实资金。批准时会按实时行情再次校验。",
            )}
          </small>
        )}
        <div className="actions">
          <button className="secondary" disabled={busy} onClick={() => decide(false)}>
            {tr("Decline", "拒绝")}
          </button>
          <button
            className="primary"
            disabled={
              busy ||
              !item ||
              (strategy && (work.state !== "draft" || !hasExecutionMode(work.spec)))
            }
            onClick={() => decide(true)}
          >
            {tr("Approve", "批准")}
          </button>
        </div>
      </div>
    </Sheet>
  );
}

function TradeLines({ trade }: { trade: Trade }) {
  const tr = useText(),
    s = trade.spec;
  return (
    <dl className="approval-lines">
      <dt>{tr("Request", "请求")}</dt>
      <dd>
        {s.symbol || tr("All markets", "全部市场")} · {tradeLabel(s, tr)}
      </dd>
      {s.quantity && s.action !== "cancel_all" && (
        <>
          <dt>{tr("Size", "数量")}</dt>
          <dd>
            {s.quantity} {s.symbol}
            {s.price && " × $" + s.price}
            {s.notional && " ≈ $" + Number(s.notional).toFixed(2)}
          </dd>
        </>
      )}
      {s.tif && (
        <>
          <dt>{tr("Execution", "执行方式")}</dt>
          <dd>
            {s.tif === "Ioc"
              ? tr("Market, limited to 0.5% from the mid", "市价，偏离中间价不超过 0.5%")
              : s.tif === "Trigger"
                ? tr("Market order when the mark crosses the trigger", "标记价格触及时以市价成交")
                : tr("Limit, rests on the book", "限价挂单")}
            {s.reduceOnly && " · " + tr("reduce only", "只减仓")}
          </dd>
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
        <dd>{executionNotice(s.executionMode, tr)}</dd>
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
        {tr(
          "· One Testnet market order attempt with signing and a 0.5% guard",
          "· 需启用签名，在 Testnet 尝试一次市价下单，偏离不超过 0.5%",
        )}
      </dd>
      <dt>{tr("Until", "有效期")}</dt>
      <dd>
        {s.lasts === "today"
          ? tr("End of today (UTC)", "今天结束（UTC）")
          : (s.lasts ?? tr("Until you cancel it", "直到你取消"))}
      </dd>
    </dl>
  );
}
