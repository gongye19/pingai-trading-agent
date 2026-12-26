import { useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  ChevronRight,
  FlaskConical,
  Search,
  Settings2,
  ShieldCheck,
  Unplug,
  X,
} from "lucide-react";
import {
  accounts,
  average,
  filledSize,
  pending,
  pnl,
  type Account,
  type Order,
  type Position,
  type Fill,
} from "../lib/accounts";
import { money } from "../lib/demo";
import { Coin } from "./art";
import { useText } from "./language";
import { Sheet } from "./panels";

type View = "positions" | "pending" | "closed" | "orders" | "fills";
type Detail = { account: Account; order?: Order; position?: Position; fill?: Fill };
const qty = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 6 });
const tone = (v: number) => (v < 0 ? "neg" : v > 0 ? "pos" : "");
const demoDate = "2026-12-26 14:00 HKT";
function AccountTitle({ a }: { a: Account }) {
  const tr = useText(),
    paper = a.venue === "paper";
  return (
    <div className="ledger-title">
      <span className={"venue-icon " + a.venue}>{paper ? <FlaskConical /> : <ShieldCheck />}</span>
      <h2>{paper ? tr("Paper trading", "模拟盘") : tr("Live trading", "实盘")}</h2>
      {!paper && <span className="testnet-chip">Hyperliquid · {tr("Testnet", "测试网")}</span>}
    </div>
  );
}

function Trend({ a }: { a: Account }) {
  const data = [...a.history, a.equity],
    low = Math.min(...data),
    scale = Math.max(...data) - low || 1;
  const p = data.map((v, i) => [(i * 174) / (data.length - 1), 50 - (44 * (v - low)) / scale]);
  const d = "M" + p.map((x) => x.join(",")).join(" L");
  const key = "equity-" + a.venue;
  return (
    <svg className="equity-trend" viewBox="0 0 180 58" aria-hidden="true">
      <defs>
        <linearGradient id={key} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".14" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={d + " L174,58 L0,58Z"} fill={"url(#" + key + ")"} />
      <path d={d} stroke="currentColor" fill="none" strokeLinejoin="round" strokeWidth="1.75" />
      <circle cx="174" cy={p.at(-1)![1]} r="3" fill="currentColor" />
    </svg>
  );
}
function Summary({ a, inspect }: { a: Account; inspect: () => void }) {
  const tr = useText(),
    delta = a.equity - (a.history[0] ?? a.equity),
    floating = a.positions.reduce((s, p) => s + pnl(p), 0);
  return (
    <section className="card ledger-summary" data-account={a.venue}>
      <div className="line">
        <AccountTitle a={a} />
        <button
          className="icon-btn"
          onClick={inspect}
          aria-label={tr("Balance details", "资金明细")}
          title={tr("Balance details", "资金明细")}
        >
          <ArrowUpRight />
        </button>
      </div>
      <div className="line ledger-balance">
        <div>
          <small>
            {tr("Account equity", "账户权益")} · {a.currency}
          </small>
          <strong>{money(a.equity)}</strong>
          {!!a.history.length ? (
            <div className="equity-change">
              <span className={tone(delta)}>
                {money(delta, true)} ({delta >= 0 ? "+" : ""}
                {((100 * delta) / a.history[0]).toFixed(2)}%)
              </span>
              <small>{tr("7 days", "近 7 天")}</small>
            </div>
          ) : (
            <small>{tr("Local paper ledger", "本地模拟账本")}</small>
          )}
        </div>
        {!!a.history.length && <Trend a={a} />}
      </div>
      <div className="ledger-metrics">
        <div>
          <small>
            {a.venue === "paper"
              ? tr("Cash available", "可用现金")
              : tr("Available margin", "可用保证金")}
          </small>
          <b>{money(a.available)}</b>
        </div>
        <div>
          <small>
            {a.venue === "paper"
              ? tr("Reserved for orders", "挂单占用")
              : tr("Margin used", "已用保证金")}
          </small>
          <b>{money(a.margin)}</b>
        </div>
        <div>
          <small>{tr("Unrealized P&L", "未实现盈亏")}</small>
          <b className={tone(floating)}>{money(floating, true)}</b>
        </div>
      </div>
    </section>
  );
}
function useLabels() {
  const tr = useText();
  return {
    positions: tr("Positions", "当前持仓"),
    pending: tr("Open orders", "当前委托"),
    closed: tr("Closed positions", "已平仓"),
    orders: tr("Order history", "全部订单"),
    fills: tr("Fills", "成交明细"),
    buy: tr("Buy", "买入"),
    sell: tr("Sell", "卖出"),
    open: tr("Resting", "挂单中"),
    partial: tr("Partially filled", "部分成交"),
    filled: tr("Filled", "已成交"),
    waiting: tr("Awaiting trigger", "待触发"),
    canceled: tr("Canceled", "已撤单"),
    rejected: tr("Rejected", "已拒绝"),
    long: tr("Long", "多头"),
    short: tr("Short", "空头"),
    entry: tr("Avg. entry", "开仓均价"),
    mark: tr("Mark price", "标记价"),
    last: tr("Last price", "最新价"),
    exit: tr("Avg. exit", "平仓均价"),
    pnl: tr("Unrealized P&L", "未实现盈亏"),
    net: tr("Realized P&L", "已实现盈亏"),
    size: tr("Size", "数量"),
    value: tr("Position value", "持仓价值"),
    price: tr("Fill price", "成交价"),
    fee: tr("Fee", "手续费"),
    limit: tr("Limit price", "限价"),
    progress: tr("Filled / Size", "已成交 / 总量"),
    time: tr("Time · HKT", "时间 · 香港"),
    state: tr("Status", "状态"),
    trigger: tr("Trigger price", "触发价"),
    avg: tr("Avg. fill", "成交均价"),
  };
}
function AccountRows({
  a,
  view,
  term,
  inspect,
}: {
  a: Account;
  view: View;
  term: string;
  inspect: (d: Detail) => void;
}) {
  const tr = useText(),
    t = useLabels(),
    paper = a.venue === "paper",
    closing = view === "closed",
    fills = view === "fills";
  const position = view === "positions" || closing;
  const rows: Detail[] = position
    ? (closing ? a.closed : a.positions).map((p) => ({ account: a, position: p }))
    : fills
      ? a.orders
          .flatMap((order) => order.fills.map((fill) => ({ account: a, order, fill })))
          .sort((x, y) => y.fill!.time.localeCompare(x.fill!.time))
      : a.orders.filter((o) => view !== "pending" || pending(o)).map((order) => ({ account: a, order }));
  const results = rows.filter((r) => {
    const o = r.order ?? r.position!.entry;
    return [o.symbol, o.id, r.position?.exit?.id, o.strategy, t[o.state], t[o.side]]
      .join(" ")
      .toLowerCase()
      .includes(term.trim().toLowerCase());
  });
  const columns = position
    ? [t.entry, closing ? t.exit : paper ? t.last : t.mark, closing ? t.net : t.pnl]
    : fills
      ? [t.price, t.size, t.fee]
      : [t.limit, t.progress, t.state];
  return (
    <section className="card ledger-records" data-ledger={a.venue}>
      <div className="ledger-list-title">
        <b>{paper ? tr("Paper", "模拟盘") : tr("Live · Testnet", "实盘 · 测试网")}</b>
        <span>{results.length}</span>
        <small>{a.currency}</small>
      </div>
      <div className="ledger-row ledger-labels">
        <span>{tr("Asset", "标的")}</span>
        {columns.map((c) => (
          <span key={c}>{c}</span>
        ))}
        <span />
      </div>
      {results.map(({ position: p, order, fill }, i) => {
        const o = order ?? p!.entry;
        return (
          <button
            className="ledger-row"
            key={o.id + (fill?.time ?? "") + i}
            onClick={() => inspect({ account: a, position: p, order, fill })}
          >
            <span className="ledger-asset">
              <Coin asset={o.symbol} size={30} />
              <span>
                <b>{o.symbol}</b>
                <small>
                  {p
                    ? (o.side === "buy" ? t.long : t.short) + " · " + qty(filledSize(o))
                    : t[o.side] + " · " + (fill?.time ?? o.time).slice(0, 5)}
                </small>
              </span>
            </span>
            {p ? (
              <>
                <span>{qty(average(o)!)}</span>
                <span>{qty(p.mark)}</span>
                <span className={tone(pnl(p))}>
                  {money(pnl(p), true)}
                  <small>
                    {p.exit
                      ? p.exit.time.slice(0, 5)
                      : ((100 * pnl(p)) / (average(o)! * filledSize(o))).toFixed(2) + "%"}
                  </small>
                </span>
              </>
            ) : fill ? (
              <>
                <span>{qty(fill.price)}</span>
                <span>{qty(fill.size)}</span>
                <span>
                  {money(fill.fee)}
                  <small>{fill.time.slice(6)}</small>
                </span>
              </>
            ) : (
              <>
                <span>
                  {qty(o.price)}
                  {o.trigger && <small>{o.trigger}</small>}
                </span>
                <span>
                  {qty(filledSize(o))} / {qty(o.size)}
                </span>
                <span>
                  <span className={"order-badge " + o.state}>{t[o.state]}</span>
                </span>
              </>
            )}
            <ChevronRight size={14} />
          </button>
        );
      })}
      {!results.length && (
        <div className="ledger-empty">
          {term ? tr("No matching records", "无匹配记录") : tr("No records", "暂无记录")}
        </div>
      )}
    </section>
  );
}
function Details({
  current,
  close,
  inspect,
  go,
}: {
  current: Detail;
  close: () => void;
  inspect: (d: Detail) => void;
  go: (s: string) => void;
}) {
  const { account: a, order: o, position: p, fill: f } = current,
    tr = useText(),
    t = useLabels(),
    paper = a.venue === "paper";
  const row = (title: string, value: string, cls = "") => (
    <div className="line ledger-datum">
      <span>{title}</span>
      <b className={cls}>{value}</b>
    </div>
  );
  const linked = o ?? p?.entry;
  const orderButton = (order: Order, label: string) => (
    <button className="ledger-jump" onClick={() => inspect({ account: a, order })}>
      {label} · {order.id}
      <ChevronRight size={16} />
    </button>
  );
  return (
    <Sheet
      title={
        f
          ? tr("Fill details", "成交详情")
          : o
            ? tr("Order details", "订单详情")
            : p
              ? p.exit
                ? tr("Closed position", "已平仓详情")
                : tr("Position details", "持仓详情")
              : tr("Balance details", "资金明细")
      }
      close={close}
    >
      <div className="sheet-body ledger-sheet">
        <AccountTitle a={a} />
        <small>
          {a.history.length
            ? tr("Sample data", "示例数据") + " · " + demoDate
            : tr("Local simulation", "本地模拟")}{" "}
          · {a.currency}
        </small>
        {linked && (
          <div className="ledger-asset">
            <Coin asset={linked.symbol} size={34} />
            <h2>
              {linked.symbol}
              {paper ? "" : "-PERP"}
            </h2>
          </div>
        )}
        {!linked && (
          <>
            {row(tr("Account equity", "账户权益"), money(a.equity))}
            {paper &&
              row(t.value, money(a.positions.reduce((sum, x) => sum + x.mark * filledSize(x.entry), 0)))}
            {row(
              paper ? tr("Reserved for orders", "挂单占用") : tr("Margin used", "已用保证金"),
              money(a.margin),
            )}
            {row(
              paper ? tr("Cash available", "可用现金") : tr("Available margin", "可用保证金"),
              money(a.available),
            )}
            {a.withdrawable !== undefined &&
              row(tr("Withdrawable", "可提取余额"), money(a.withdrawable))}
            <p>
              {paper
                ? tr(
                    "Equity includes positions at the last price and all cash, including order reserves.",
                    "模拟盘权益包括按最新价计算的持仓市值、可用现金和挂单占用。",
                  )
                : tr(
                    "Perpetuals only. Available margin and withdrawable balance are separate values.",
                    "仅展示永续合约账户。可用保证金与可提取余额分别列示。",
                  )}
            </p>
          </>
        )}
        {p && (
          <>
            {row(
              tr("Direction", "方向"),
              (p.entry.side === "buy" ? t.long : t.short) + (paper ? "" : " · " + p.leverage + "×"),
            )}
            {row(t.size, qty(filledSize(p.entry)))}
            {row(tr("Opened · HKT", "开仓时间 · 香港"), p.entry.fills[0].time)}
            {row(t.entry, qty(average(p.entry)!))}
            {row(p.exit ? t.exit : paper ? t.last : t.mark, qty(p.mark))}
            {p.exit
              ? row(tr("Closed · HKT", "平仓时间 · 香港"), p.exit.fills.at(-1)!.time)
              : row(t.value, money(filledSize(p.entry) * p.mark))}
            {row(p.exit ? t.net : t.pnl, money(pnl(p), true), tone(pnl(p)))}
            {p.exit && (
              <p>
                {tr(
                  "Net of trading fees. No funding payments in this sample.",
                  "已扣交易手续费，本例无资金费。",
                )}
              </p>
            )}
            {orderButton(p.entry, tr("Opening order", "开仓订单"))}
            {p.exit && orderButton(p.exit, tr("Closing order", "平仓订单"))}
          </>
        )}
        {o && f && (
          <>
            {row(t.time, f.time)}
            {row(tr("Side", "方向"), t[o.side])}
            {row(t.price, qty(f.price))}
            {row(t.size, qty(f.size))}
            {row(t.fee, money(f.fee))}
            {orderButton(o, tr("Parent order", "所属订单"))}
          </>
        )}
        {o && !f && (
          <>
            {row(tr("Order ID", "订单号"), o.id)}
            {row(t.state, t[o.state])}
            {row(t.time, o.time)}
            {row(tr("Side", "方向"), t[o.side])}
            {o.trigger && row(t.trigger, o.trigger)}
            {row(t.limit, qty(o.price))}
            {row(t.progress, qty(filledSize(o)) + " / " + qty(o.size))}
            {pending(o) && row(tr("Remaining", "剩余数量"), qty(o.size - filledSize(o)))}
            {o.state === "rejected" && (
              <p>{tr("Rejected due to insufficient margin.", "保证金不足，订单被拒绝。")}</p>
            )}
            {o.state === "waiting" && (
              <p>
                {tr(
                  "The trigger has not been reached. This order is not resting on the book.",
                  "触发条件尚未满足，委托尚未进入订单簿。",
                )}
              </p>
            )}
            {o.state === "open" && (
              <p>
                {tr(
                  "Resting on the book. Queue rank is unavailable.",
                  "已挂单等待成交，暂不提供排队名次。",
                )}
              </p>
            )}
            {o.fills.length > 0 && row(t.avg, qty(average(o)!))}
            {o.fills.map((fill, i) => (
              <button
                key={i}
                className="ledger-jump"
                onClick={() => inspect({ account: a, order: o, fill })}
              >
                {fill.time} · {qty(fill.size)} @ {qty(fill.price)}
                <ChevronRight size={16} />
              </button>
            ))}
          </>
        )}
        {linked?.strategy && (
          <button className="ledger-jump" onClick={() => go("strategy/" + linked.strategy)}>
            {tr("Source strategy", "来源策略")}
            <ArrowRight size={16} />
          </button>
        )}
      </div>
    </Sheet>
  );
}
export function TradingAccounts({
  go,
  settings,
  configured,
  local,
}: {
  go: (s: string) => void;
  settings: () => void;
  configured: boolean;
  local: Account;
}) {
  const tr = useText(),
    t = useLabels();
  const [demo, sample] = useState(!local.equity),
    [view, select] = useState<View>("positions"),
    [term, find] = useState(""),
    [detail, inspect] = useState<Detail>();
  return (
    <div className="trading-accounts">
      <div className="line ledger-tools">
        <div className="studio-tabs">
          <button aria-pressed={!demo} onClick={() => sample(false)}>
            {tr("My accounts", "我的账户")}
          </button>
          <button aria-pressed={demo} onClick={() => sample(true)}>
            {tr("Sample data", "示例数据")}
          </button>
        </div>
        <small>
          {demo
            ? tr("Sample snapshot", "示例快照") + " · " + demoDate
            : tr("No account sync", "账户未同步")}
        </small>
        <button
          aria-label={tr("Connection settings", "连接设置")}
          title={tr("Connection settings", "连接设置")}
          className="icon-btn"
          onClick={settings}
        >
          <Settings2 />
        </button>
      </div>
      {!demo && !local.equity ? (
        <div className="ledger-pair">
          {accounts.map((a) => (
            <section key={a.venue} className="card ledger-summary">
              <AccountTitle a={a} />
              <div className="ledger-empty">
                <Unplug />
                <h2>
                  {a.venue === "paper"
                    ? tr("No paper ledger connected", "模拟账本尚未接入")
                    : tr("Testnet not connected", "测试网未连接")}
                </h2>
                <p>
                  {a.venue === "paper"
                    ? tr(
                        "Backtests are separate from forward trading. No account balance is available yet.",
                        "历史回测与前向模拟分账，目前没有可读取的模拟盘余额。",
                      )
                    : configured
                      ? tr(
                          "Wallet preferences saved locally. No exchange data has been synced.",
                          "钱包偏好仅保存在本机，尚未同步交易所数据。",
                        )
                      : tr(
                          "Review your wallet settings. Real-time reads are not enabled in this preview.",
                          "可查看钱包设置，本预览尚未启用交易所读取。",
                        )}
                </p>
                <button
                  className="secondary"
                  onClick={a.venue === "paper" ? () => go("strategies") : settings}
                >
                  {a.venue === "paper" ? tr("Strategies") : tr("Connection settings", "连接设置")}
                  <ArrowRight />
                </button>
              </div>
            </section>
          ))}
        </div>
      ) : (
        <>
          <div className="ledger-pair">
            {!demo && (
              <>
                <Summary a={local} inspect={() => inspect({ account: local })} />
                <section className="card ledger-summary">
                  <AccountTitle a={accounts[1]} />
                  <div className="ledger-empty">
                    <Unplug />
                    {tr("Testnet not connected", "测试网未连接")}
                    <button className="secondary" onClick={settings}>
                      {tr("Connection settings", "连接设置")}
                    </button>
                  </div>
                </section>
              </>
            )}
            {demo &&
              accounts.map((a) => (
                <Summary key={a.venue} a={a} inspect={() => inspect({ account: a })} />
              ))}
          </div>
          <div className="line ledger-switch">
            <div>
              {(["positions", "pending", "closed", "orders", "fills"] as const).map((k) => (
                <button key={k} data-records={k} aria-pressed={k === view} onClick={() => select(k)}>
                  {t[k]}
                </button>
              ))}
            </div>
            <label className="ledger-search">
              <Search size={15} />
              <input
                type="search"
                value={term}
                onChange={(e) => find(e.target.value)}
                aria-label={tr("Filter records", "筛选记录")}
                placeholder={tr("Symbol or order ID", "标的或订单号")}
              />
              {term && (
                <button onClick={() => find("")} aria-label={tr("Clear search", "清空搜索")}>
                  <X size={14} />
                </button>
              )}
            </label>
          </div>
          <div className="ledger-pair">
            {(demo ? accounts : [local]).map((a) => (
              <AccountRows key={a.venue} a={a} view={view} inspect={inspect} term={term} />
            ))}
          </div>
        </>
      )}
      {detail && <Details current={detail} close={() => inspect(undefined)} inspect={inspect} go={go} />}
    </div>
  );
}
