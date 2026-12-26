import { useEffect, useState } from "react";
import { research } from "../lib/research";
import { prepare, type Balance } from "../lib/operations";
import { useText } from "./language";
import { useAction, useOps, TradeReview } from "./operations";

export function TestnetPanel({ initial }: { initial?: string }) {
  const tr = useText(),
    { address, signing, trades } = useOps(),
    { busy, act, error } = useAction();
  const [snapshot, set] = useState<Balance>(),
    [failed, fail] = useState(false),
    [counter, reload] = useState(0);
  const data = snapshot?.address === address ? snapshot : undefined;
  useEffect(() => {
    if (!address) return;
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
  }, [address, counter]);
  return (
    <section className="card op-card" data-account="testnet">
      <div className="line">
        <strong>Hyperliquid · Testnet</strong>
        <small>{signing ? tr("Review required", "逐笔确认") : tr("Read only", "只读")}</small>
      </div>
      {!address ? (
        <form
          className="op-fields"
          onSubmit={(e) => {
            e.preventDefault();
            const input = new FormData(e.currentTarget);
            void act(() => research("wallet", "POST", { address: input.get("address") }));
          }}
        >
          <label>
            {tr("Testnet account · public address only", "测试网账户 · 仅限公开地址")}
            <input
              name="address"
              required
              pattern="0x[0-9a-fA-F]{40}"
              placeholder="0x…"
              defaultValue={initial}
            />
          </label>
          <button className="secondary" disabled={busy}>
            {tr("Connect read-only", "只读连接")}
          </button>
        </form>
      ) : (
        <>
          <small>{address}</small>
          <div className="actions start">
            <button className="secondary" onClick={() => reload(counter + 1)}>
              {tr("Refresh", "刷新")}
            </button>
            <button
              className="subtle"
              disabled={busy}
              onClick={() => void act(() => research("wallet", "POST", { address: null }))}
            >
              {tr("Disconnect", "断开连接")}
            </button>
          </div>
          {failed ? (
            <small role="alert">
              {tr("Sync failed. Displayed data may be stale.", "同步失败，已有数据可能过期。")}
            </small>
          ) : (
            !data && <small>{tr("Syncing…", "同步中…")}</small>
          )}
          {data && (
            <>
              <small>{new Date(data.asOf).toLocaleString()} · USDC</small>
              <div className="line">
                <b>
                  {tr("Equity", "权益")} {data.equity}
                </b>
                <span>
                  {tr("Available", "可用")} {data.available}
                </span>
                <span>
                  {tr("Margin", "保证金")} {data.margin}
                </span>
              </div>
              <details open>
                <summary>
                  {tr("Positions", "持仓")} · {data.positions.length}
                </summary>
                {data.positions.map((x) => (
                  <div className="line" key={x.coin}>
                    <b>
                      {x.coin} × {x.szi}
                    </b>
                    <span>
                      @ {x.entryPx} · P&L {x.unrealizedPnl}
                    </span>
                  </div>
                ))}
              </details>
              <details open>
                <summary>
                  {tr("Open orders", "挂单")} · {data.orders.length}
                </summary>
                {data.orders.map((x) => (
                  <div className="line" key={x.oid}>
                    #{x.oid} {x.coin} {x.side} {x.sz}/{x.origSz} @ {x.limitPx}
                    <button
                      className="subtle"
                      disabled={busy || failed}
                      onClick={() => void act(() => prepare({ kind: "cancel", oid: String(x.oid) }))}
                    >
                      {tr("Review cancellation", "复核撤单")}
                    </button>
                  </div>
                ))}
              </details>
              <details>
                <summary>
                  {tr("Order history", "历史订单")} · {data.history.length}
                </summary>
                <div className="op-log">
                  {data.history.map(({ order: x, status }, i) => (
                    <div key={i}>
                      #{x.oid} {x.coin} {x.side} · {x.origSz} @ {x.limitPx} · {status}
                    </div>
                  ))}
                </div>
              </details>
              <details>
                <summary>
                  {tr("Fills & realized P&L", "成交与已实现盈亏")} · {data.fills.length}
                </summary>
                <div className="op-log">
                  {data.fills.map((x) => (
                    <div key={x.tid}>
                      {new Date(x.time).toLocaleString()} · #{x.oid} · {x.coin} {x.dir} {x.sz} @ {x.px} ·
                      P&L {x.closedPnl} · {tr("Fee", "费用")} {x.fee}
                    </div>
                  ))}
                </div>
              </details>
            </>
          )}
          {trades
            .filter((t) => t.address === address)
            .slice(0, 10)
            .map((x) => (
              <TradeReview key={x.id} item={x} />
            ))}
        </>
      )}
      {error && <small role="alert">{error}</small>}
    </section>
  );
}
