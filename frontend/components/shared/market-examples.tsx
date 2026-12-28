import { useState } from "react";
import { ChevronRight } from "lucide-react";
import examples from "../../lib/market-examples.json";
import { money } from "../../lib/local/demo";
import { Sheet } from "../workspace/panels";
import { Coin } from "./art";
import { Trend } from "./trend";
import { useText } from "./language";
import "./market-examples.css";

// Public snapshots have no workspace IDs. They never enter sync, chat context or execution.
type Example = (typeof examples)[number];
type Kind = "signals" | "ideas" | "backtests" | "strategies";

export function MarketExamples({ kind, query = "" }: { kind: Kind; query?: string }) {
  const tr = useText();
  const [picked, pick] = useState<Example>();
  const signals = kind === "signals", ideas = kind === "ideas";
  const label = (e: Example) => signals
    ? tr(`Daily drop ≥ ${e.pct}%`, `单日跌幅 ≥ ${e.pct}%`)
    : ideas ? tr(`Rebound after a ${e.pct}% drop?`, `跌幅达 ${e.pct}% 后次日反弹？`)
    : tr(`Buy the dip · ${e.hold}d hold`, `回调买入 · 持有 ${e.hold} 天`);
  const rows = examples.filter(e =>
    (e.symbol + " " + label(e)).toLowerCase().includes(query.trim().toLowerCase()));
  if (signals) rows.sort((a, b) => b.signal.localeCompare(a.signal));
  const rate = (e: Example) => (100 * e.rebounds / e.observed).toFixed(1) + "%";
  return (
    <div className="market-examples">
      <div className="example-cap">
        <span>{tr("Historical examples", "历史示例")} · Testnet</span>
        <span>{signals ? tr("Last match", "上次触发") : ideas ? tr("Next day up", "次日上涨率") : tr("90D P&L", "90 天盈亏")}</span>
      </div>
      {rows.map(e => (
        <button type="button" className="example-row" key={e.symbol} onClick={() => pick(e)}>
          <Coin asset={e.symbol} size={33} />
          <span><b>{e.symbol}</b><small>{label(e)}</small></span>
          {!signals && !ideas && <Trend points={e.points} net={e.net} />}
          <span>
            {signals ? <><b className="neg">{e.change}%</b><small>{e.signal}</small></>
            : ideas ? <><b>{rate(e)}</b><small>{e.rebounds} / {e.observed}</small></>
            : <b className={e.net < 0 ? "neg" : "pos"}>{money(e.net, true)}</b>}
          </span>
          <ChevronRight size={16} aria-hidden />
        </button>
      ))}
      {!rows.length && <p className="empty">{tr("No matches", "没有匹配的记录")}</p>}
      {picked && <Sheet title={picked.symbol + " · " + label(picked)} close={() => pick(undefined)} center>
        <div className="example-detail">
          <small>Hyperliquid Testnet · {picked.start} – {picked.end} UTC</small>
          <p>{tr(
            `The daily close fell at least ${picked.pct}% from the previous close. The last match was ${picked.signal} (${picked.change}%).`,
            `当日收盘价较前一日下跌至少 ${picked.pct}%。最近一次在 ${picked.signal}，当日涨跌幅为 ${picked.change}%。`,
          )}</p>
          <p>{tr(
            `The next close was higher in ${picked.rebounds} of ${picked.observed} completed observations (${rate(picked)}).`,
            `${picked.observed} 次有次日收盘价的观测中，${picked.rebounds} 次次日上涨（${rate(picked)}）。`,
          )}</p>
          <h3>{tr("90-day backtest", "90 天历史回测")}</h3>
          <p>{tr(
            `Start with $1,000. Buy $100 at the next open on each match and sell at the open ${picked.hold} days later. Fees and slippage excluded.`,
            `初始资金 1,000 美元。每次触发后于次日开盘买入 100 美元，持有 ${picked.hold} 天后于开盘卖出。未计费用和滑点。`,
          )}</p>
          <Trend points={picked.points} net={picked.net} />
          <dl>{[
            [tr("Backtest P&L", "回测盈亏"), money(picked.net, true)],
            [tr("Maximum drawdown", "最大回撤"), picked.drawdown + "%"],
            [tr("Entries / exits", "入场 / 离场"), picked.entries + " / " + picked.exits],
          ].map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
          <small>{tr("Read-only example. No live monitoring or orders.", "只读历史示例，未启动监控或下单。")}</small>
        </div>
      </Sheet>}
    </div>
  );
}
