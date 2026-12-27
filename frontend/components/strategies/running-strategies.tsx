import { ChevronRight, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { receiptState, changedAgent } from "../../lib/accounts/execution";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import { Sheet } from "../workspace/panels";
import { Coin } from "../shared/art";
import { performance, type Ledger } from "../../lib/api/performance";
import { marketChart, type Chart } from "../../lib/api/market";
import { runningItems, observedBars, type Period, type Profit } from "../../lib/strategies/running";
import type { WorkItem } from "../../lib/api/operations";
import { RunningChart, figure } from "./running-chart";
import "./running-strategies.css";

const time = (v: string | number) => {
  const date = new Date(v);
  return Number.isFinite(date.getTime()) ? date.toISOString().slice(0, 19).replace("T", " ") : "—";
};
function Net({ value }: { value?: string | null }) {
  const amount = value == null ? null : Number(value);
  return (
    <b className={amount ? (amount > 0 ? "run-buy" : "run-sell") : ""}>{figure(amount, true)}</b>
  );
}

export function RunningStrategies({ query = "", profit }: { query?: string; profit?: Profit }) {
  const tr = useText(),
    ops = useOps();
  const [selected, select] = useState("");
  const [filter, change] = useState<Profit>("all");
  if (!ops.enabled || ops.offline)
    return (
      <div role="alert" className="running-empty">
        {tr("Workspace disconnected", "工作区已断开")}{" "}
        {ops.enabled && (
          <button className="secondary" onClick={() => void ops.refresh()}>
            {tr("Retry", "重试")}
          </button>
        )}
      </div>
    );
  if (ops.loading) return <p role="status">{tr("Loading…", "加载中…")}</p>;
  const rows = runningItems(ops.items, ops.address, query, profit ?? filter);
  const current = rows.find((r) => r.id === selected);
  return (
    <section className="running-view">
      <div className="running-line">
        <b>Hyperliquid Testnet</b>
        {!profit && (
          <div className="running-switch">
            {(["all", "profit", "loss"] as const).map((k, n) => (
              <button key={k} aria-pressed={k === filter} onClick={() => change(k)}>
                {[tr("All", "全部"), tr("Profit", "盈利"), tr("Loss", "亏损")][n]}
              </button>
            ))}
          </div>
        )}
      </div>
      {!rows.length ? (
        <div className="running-empty">
          {!ops.address
            ? tr(
                "Connect a Testnet address to view running strategies.",
                "绑定 Testnet 公开地址后可查看运行中的策略。",
              )
            : tr("No matching running Testnet strategies.", "暂无符合条件的运行中 Testnet 策略。")}
        </div>
      ) : (
        <div className="running-list">
          <div className="running-row running-labels">
            <span>{tr("Strategy", "策略")}</span>
            <span>{tr("Next check", "下次检查")}</span>
            <span>{tr("Position", "持仓数量")}</span>
            <span>{tr("Gross P&L · USD", "毛盈亏 · USD")}</span>
          </div>
          {rows.map((item) => (
            <button
              className="running-row"
              key={item.id}
              onClick={() => select(item.id)}
              aria-haspopup="dialog"
            >
              <span className="running-title">
                <Coin asset={item.spec.symbol!} size={32} />
                <span>
                  <b>{item.spec.name || item.spec.symbol}</b>
                  <small>
                    {item.spec.symbol} ·{" "}
                    {item.testnet?.busy
                      ? tr("Order pending", "订单待核实")
                      : !ops.signing || changedAgent(item.spec, ops.agentId)
                        ? tr("Orders blocked", "已阻止送单")
                        : tr("Running", "运行中")}
                  </small>
                </span>
              </span>
              <span>{item.due ? new Date(item.due).toLocaleString() : "—"}</span>
              <span>{item.testnet?.quantity ?? "—"}</span>
              <Net value={item.testnet?.net} />
              <ChevronRight size={16} />
            </button>
          ))}
        </div>
      )}
      {current && ops.address && (
        <Sheet center title={current.spec.name || current.spec.symbol!} close={() => select("")}>
          <Detail key={current.id + ops.address} item={current} address={ops.address} />
        </Sheet>
      )}
    </section>
  );
}
function Detail({ item, address }: { item: WorkItem; address: string }) {
  const tr = useText();
  const [range, setRange] = useState<Period>("30D");
  const [refresh, reload] = useState(0);
  const [ledger, set] = useState<Ledger | null>();
  const [orders, showOrders] = useState(false);
  useEffect(() => {
    let live = true;
    set(undefined);
    performance(item.id, address, item.spec.symbol!).then(
      (r) => {
        if (live) set(r);
      },
      () => {
        if (live) set(null);
      },
    );
    return () => {
      live = false;
    };
  }, [item.id, address, item.spec.symbol, refresh]);
  const retry = () => reload((n) => n + 1);
  return (
    <div className="sheet-body running-detail">
      <div className="running-line">
        <b>{ledger?.symbol ?? item.spec.symbol} · Hyperliquid Testnet</b>
        {ledger && <span>{time(ledger.asOf)} UTC</span>}
        <button className="subtle" onClick={retry} disabled={ledger === undefined}>
          <RefreshCw size={14} />
          {tr("Refresh", "刷新")}
        </button>
      </div>
      {ledger === undefined ? (
        <p role="status">{tr("Loading receipts…", "读取成交回执中…")}</p>
      ) : ledger === null ? (
        <p role="alert">
          {tr(
            "Receipts unavailable. Refresh to recheck the account and strategy.",
            "回执暂不可用，请刷新核对账户和策略。",
          )}
        </p>
      ) : (
        <>
          <div className="running-line">
            <div className="running-switch">
              {(["1D", "7D", "30D", "90D"] as const).map((p) => (
                <button key={p} aria-pressed={p === range} onClick={() => setRange(p)}>
                  {p}
                </button>
              ))}
            </div>
            <span>
              {tr("Fills since start", "启动以来成交")} · {ledger.fills.length}
            </span>
          </div>
          <History key={range} ledger={ledger} range={range} />
          <div className="running-line">
            <div className="running-switch">
              <button aria-pressed={!orders} onClick={() => showOrders(false)}>
                {tr("Fills", "成交")}
              </button>
              <button aria-pressed={orders} onClick={() => showOrders(true)}>
                {tr("Orders", "订单")}
              </button>
            </div>
            <small>{tr("Latest 30 · UTC", "最近 30 条 · UTC")}</small>
          </div>
          <table>
            <thead>
              <tr>
                <th>{orders ? tr("Requested", "请求时间") : tr("Filled", "成交时间")}</th>
                <th>{tr("Side", "方向")}</th>
                <th>{tr("Filled size", "成交量")}</th>
                <th>{orders ? tr("Average", "均价") : tr("Price", "成交价")}</th>
                <th>{tr("Order", "订单号")}</th>
                {orders && <th>{tr("State", "状态")}</th>}
              </tr>
            </thead>
            <tbody>
              {(orders ? ledger.orders : ledger.fills.slice(-30).reverse()).map((r, k) => (
                <tr key={k}>
                  <td>{time("created" in r ? r.created : r.time)}</td>
                  <td className={r.side === "buy" ? "run-buy" : "run-sell"}>
                    {r.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")}
                  </td>
                  <td>{"size" in r ? r.size : (r.quantity ?? "—")}</td>
                  <td>{"price" in r ? r.price : (r.average ?? "—")}</td>
                  <td>{r.oid ?? "—"}</td>
                  {"state" in r && <td>{receiptState(r.state, tr)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
          {!(orders ? ledger.orders.length : ledger.fills.length) && (
            <p className="running-empty">
              {orders
                ? tr("No orders yet", "暂无订单")
                : tr("No confirmed fill details", "暂无逐笔成交明细")}
            </p>
          )}
        </>
      )}
    </div>
  );
}
function History({ ledger, range }: { ledger: Ledger; range: Period }) {
  const tr = useText();
  const [chart, save] = useState<Chart | null>();
  useEffect(() => {
    let active = true;
    marketChart("hl:" + ledger.symbol, range).then(
      (c) => {
        if (active) save(c);
      },
      () => {
        if (active) save(null);
      },
    );
    return () => {
      active = false;
    };
  }, [ledger.symbol, range]);
  const bars = chart ? observedBars(chart, ledger, range) : [];
  return (
    <>
      {chart === undefined ? (
        <p role="status">{tr("Loading candles…", "正在加载蜡烛图…")}</p>
      ) : chart && bars.length ? (
        <>
          <small>
            {chart.interval} · {chart.currency} · {time(chart.asOf)} UTC{" "}
            {bars.some((b) => b.gap) && tr(" · Missing candles", " · 行情有缺口")}
          </small>
          <RunningChart bars={bars} />
        </>
      ) : (
        <p role="alert">
          {tr("Testnet candles unavailable. Refresh to retry.", "暂无测试网行情，请刷新重试。")}
        </p>
      )}
      {!ledger.complete ? (
        <p role="status">
          {tr(
            "Waiting for itemized fills. See order totals below.",
            "逐笔成交待核对，暂不绘制盈亏，汇总见下方订单。",
          )}
        </p>
      ) : !ledger.fills.length ? (
        <p>
          {tr(
            "Gross P&L will appear after the first confirmed fill.",
            "首笔成交确认后显示毛盈亏曲线。",
          )}
        </p>
      ) : bars.length > 0 && !bars.some((b) => b.net !== null) ? (
        <p>{tr("No prices after the first fill yet.", "尚无首笔成交后的价格。")}</p>
      ) : null}
    </>
  );
}
