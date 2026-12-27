import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { research } from "../lib/research";
import { prepare, type Balance } from "../lib/operations";
import { useText } from "./language";
import { useAction, useOps, TradeReview } from "./operations";

export function TestnetPanel() {
  const tr = useText(),
    { address, signing, trades, offline } = useOps(),
    { busy, act, error } = useAction();
  const [tab, select] = useState<"positions" | "orders" | "history" | "fills">("positions");
  const [snapshot, set] = useState<Balance>(),
    [failed, fail] = useState(false),
    [counter, reload] = useState(0);
  const data = snapshot?.address === address ? snapshot : undefined;
  useEffect(() => {
    if (!address || offline) return;
    let disposed = false;
    const update = async () => {
      try {
        const result = await research<Balance>("account");
        if (!disposed) {
          set(result);
          fail(false);
        }
      } catch {
        if (!disposed) fail(true);
      }
    };
    void update();
    const timer = setInterval(update, 30000);
    return () => {
      disposed = true;
      clearInterval(timer);
    };
  }, [address, counter, offline]);
  const labels = {
    positions: tr("Positions", "持仓"),
    orders: tr("Open orders", "挂单"),
    history: tr("Order history", "历史订单"),
    fills: tr("Fills", "成交"),
  };
  const asset = tr("Asset", "资产"),
    size = tr("Size", "数量"),
    price = tr("Price", "价格"),
    order = tr("Order", "订单");
  const columns = {
    positions: [asset, size, tr("Entry price", "开仓价"), tr("Unrealized P&L", "未实现盈亏")],
    orders: [order, asset, tr("Side", "方向"), tr("Remaining / total", "剩余 / 总量"), price, ""],
    history: [order, asset, tr("Side", "方向"), size, price, tr("Status", "状态")],
    fills: [
      tr("Time", "时间"),
      order,
      asset,
      tr("Side", "方向"),
      size,
      price,
      tr("Realized P&L", "已实现盈亏"),
      tr("Fee", "费用"),
    ],
  };
  const rows = !data
    ? []
    : tab === "positions"
      ? data.positions.map((x) => [x.coin, x.szi, x.entryPx, x.unrealizedPnl])
      : tab === "orders"
        ? data.orders.map((x) => [
            "#" + x.oid,
            x.coin,
            x.side,
            x.sz + " / " + x.origSz,
            x.limitPx,
            <button
              key={x.oid}
              className="subtle"
              disabled={busy || failed || offline}
              onClick={() => void act(() => prepare({ kind: "cancel", oid: String(x.oid) }))}
            >
              {tr("Review cancellation", "复核撤单")}
            </button>,
          ])
        : tab === "history"
          ? data.history.map(({ order: x, status }) => [
              "#" + x.oid,
              x.coin,
              x.side,
              x.origSz,
              x.limitPx,
              status,
            ])
          : data.fills.map((x) => [
              new Date(x.time).toLocaleString(),
              "#" + x.oid,
              x.coin,
              x.dir,
              x.sz,
              x.px,
              x.closedPnl,
              x.fee,
            ]);
  return (
    <>
      <section data-account="testnet" className="account-stats">
        <div className="line">
          <code>{address}</code>
          <small>{signing ? tr("Signing enabled", "签名已启用") : tr("Read only", "只读")}</small>
        </div>
        {data && (
          <div className="balances">
            {[
              [tr("Equity", "权益"), data.equity],
              [tr("Available", "可用"), data.available],
              [tr("Margin", "保证金"), data.margin],
            ].map(([label, value]) => (
              <div key={label}>
                <small>{label} · USDC</small>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
        )}
        <footer className="line">
          <small aria-live="polite">
            {failed || offline
              ? tr("Sync failed. Data may be stale.", "同步失败，已有数据可能过期。")
              : !data
                ? tr("Syncing…", "同步中…")
                : tr("Updated ", "更新于 ") + new Date(data.asOf).toLocaleString()}
          </small>
          <button className="subtle" disabled={offline} onClick={() => reload((n) => n + 1)}>
            <RefreshCw size={14} />
            {tr("Refresh", "刷新")}
          </button>
        </footer>
      </section>
      {data && (
        <section className="account-ledger">
          <div className="view-tabs" role="group" aria-label={tr("Account records", "账户记录")}>
            {(Object.keys(labels) as (keyof typeof labels)[]).map((key) => (
              <button key={key} aria-pressed={tab === key} onClick={() => select(key)}>
                {labels[key]} <span>{data[key].length}</span>
              </button>
            ))}
          </div>
          {rows.length ? (
            <div className="table-scroll" tabIndex={0}>
              <table aria-label={labels[tab]}>
                <thead>
                  <tr>
                    {columns[tab].map((c) => (
                      <th key={c}>{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, i) => (
                    <tr key={i}>
                      {row.map((cell, j) => (
                        <td key={j}>{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty">{tr("No records", "暂无记录")}</p>
          )}
        </section>
      )}
      {error && <small role="alert">{error}</small>}
      {trades
        .filter((t) => t.address === address)
        .slice(0, 10)
        .map((x) => (
          <TradeReview key={x.id} item={x} />
        ))}
    </>
  );
}
