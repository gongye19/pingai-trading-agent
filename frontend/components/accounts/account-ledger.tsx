import { useState } from "react";
import { displayAmount } from "../../lib/accounts/account-snapshot";
import { prepare, type Balance } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { AccessLink } from "./wallet-access";
import { useAction, useOps } from "../operations/operations";
import { Coin } from "../shared/art";

export function AccountLedger({
  data,
  exact,
  disabled,
}: {
  data: Balance;
  exact: boolean;
  disabled: boolean;
}) {
  const tr = useText(),
    { address, signing } = useOps(),
    { busy, act, error } = useAction();
  const labels = {
    positions: tr("Positions", "持仓"),
    orders: tr("Open orders", "挂单"),
    history: tr("Order history", "历史订单"),
    fills: tr("Fills", "成交"),
  };
  type Tab = keyof typeof labels;
  const [tab, select] = useState<Tab>("positions");
  const asset = tr("Asset", "资产"),
    size = tr("Size", "数量"),
    price = tr("Price", "价格"),
    order = tr("Order", "订单"),
    side = tr("Side", "方向");
  const columns = {
    positions: [asset, side, size, tr("Entry price", "开仓价"), tr("Unrealized P&L", "未实现盈亏")],
    orders: [
      asset,
      order,
      side,
      tr("Remaining / total", "剩余 / 总量"),
      price,
      tr("Action", "操作"),
    ],
    history: [asset, order, side, size, price, tr("Status", "状态")],
    fills: [
      asset,
      tr("Time", "时间"),
      order,
      side,
      size,
      price,
      tr("Realized P&L", "已实现盈亏"),
      tr("Fee", "费用"),
    ],
  };
  function amount(value: string, pnl = false) {
    const tone = !pnl || !Number(value) ? undefined : Number(value) > 0 ? "pos" : "neg";
    return (
      <span className={tone} title={value}>
        {exact ? (value ?? "—") : displayAmount(value)}
      </span>
    );
  }
  function coin(symbol: string) {
    return (
      <span className="entity">
        <Coin asset={symbol} size={22} />
        {symbol}
      </span>
    );
  }
  function direction(value: string) {
    if (value === "B" || value === "buy") return <span className="pos">{tr("Buy", "买入")}</span>;
    if (value === "A" || value === "sell") return <span className="neg">{tr("Sell", "卖出")}</span>;
    return value;
  }
  const rows =
    tab === "positions"
      ? data.positions.map((x) => [
          coin(x.coin),
          Number(x.szi) > 0 ? (
            <span className="pos">{tr("Long", "多仓")}</span>
          ) : Number(x.szi) < 0 ? (
            <span className="neg">{tr("Short", "空仓")}</span>
          ) : (
            "—"
          ),
          x.szi,
          amount(x.entryPx),
          amount(x.unrealizedPnl, true),
        ])
      : tab === "orders"
        ? data.orders.map((x) => [
            coin(x.coin),
            "#" + x.oid,
            direction(x.side),
            x.sz + " / " + x.origSz,
            amount(x.limitPx),
            !address || !signing ? (
              <AccessLink key={x.oid} need="signing" />
            ) : (
              <button
                key={x.oid}
                className="subtle"
                disabled={busy || disabled}
                onClick={() => void act(() => prepare({ kind: "cancel", oid: String(x.oid) }))}
              >
                {tr("Review cancellation", "复核撤单")}
              </button>
            ),
          ])
        : tab === "history"
          ? data.history.map(({ order: x, status }) => [
              coin(x.coin),
              "#" + x.oid,
              direction(x.side),
              x.origSz,
              amount(x.limitPx),
              status,
            ])
          : data.fills.map((x) => [
              coin(x.coin),
              new Date(x.time).toLocaleString(tr("en-US", "zh-CN")),
              "#" + x.oid,
              x.dir,
              x.sz,
              amount(x.px),
              amount(x.closedPnl, true),
              amount(x.fee),
            ]);
  return (
    <section className="account-ledger">
      <div className="view-tabs" role="group" aria-label={tr("Account records", "账户记录")}>
        {(Object.keys(labels) as Tab[]).map((key) => (
          <button key={key} aria-pressed={tab === key} onClick={() => select(key)}>
            {labels[key]} <span>{data[key].length}</span>
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      {rows.length ? (
        <div className="table-scroll" key={tab} tabIndex={0}>
          <table aria-label={labels[tab]}>
            <thead>
              <tr>
                {columns[tab].map((label) => (
                  <th scope="col" key={label}>
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i}>
                  {row.map((cell, j) => (
                    <td key={j} data-label={columns[tab][j]}>
                      {cell}
                    </td>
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
  );
}
