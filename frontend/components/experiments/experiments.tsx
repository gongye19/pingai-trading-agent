import "./backtests.css";
import { backtestRules, matchesOutcome, trialStamp, type Outcome } from "./backtest-options";
import { closingPnL, tradeCounts } from "../../lib/experiments/trade-series";
import { Progress } from "../chat/run-tools";
import { TradeChart } from "./trade-chart";
import { dataName } from "../../lib/api/research";
import { useText, useTime } from "../shared/language";
import { useState } from "react";
import { ArrowUpRight, FlaskConical } from "lucide-react";
import { money } from "../../lib/local/demo";
import {
  describe,
  periodName,
  trialTape,
  trialTitle,
  type Trial,
  type Studio,
} from "../../lib/local/studio";
import { Trend } from "../shared/trend";
import { Coin } from "../shared/art";
import { Plot } from "../shared/performance";

function ExperimentCard({ trial: t, open }: { trial: Trial; open: (t: Trial) => void }) {
  const tr = useText();
  const when = useTime();
  const run = t.state === "Completed" ? t.result : undefined;
  const counts = run && tradeCounts(run, t.remote?.plan.side === "short");
  return (
    <button className="card lab-row" data-experiment={t.id} onClick={() => open(t)}>
      <span className="line">
        <span className="entity">
          {t.rule ? <Coin asset={t.rule.symbol} size={29} /> : <FlaskConical size={20} />}
          <small>
            {t.rule?.symbol ?? tr("Research", "研究")}
            {trialStamp(t.date, when)}
          </small>
        </span>
        <span className="status" data-state={t.state}>
          {t.state === "Running" ? tr("Calculating", "计算中") : tr(t.state)}
        </span>
      </span>
      <b>{tr(trialTitle(t))}</b>
      <small>
        {t.parent ? tr("Revision · ") : ""}
        {t.rule ? tr(describe(t)) : tr("Research idea")}
      </small>
      <span className="line lab-metrics">
        {run ? (
          <>
            <span>
              <small>
                {tr("Net P&L")} · {tr(periodName(t.window), t.window + " 天")}
              </small>
              <strong className={run.net < 0 ? "neg" : run.net > 0 ? "pos" : undefined}>
                {money(run.net, true)}
              </strong>
            </span>
            <Trend points={run.points} net={run.net} />
          </>
        ) : t.state === "Running" ? (
          <Progress trial={t} />
        ) : (
          <small>{tr(t.outcome || t.state)}</small>
        )}
      </span>
      {run && counts && (
        <span className="line lab-foot">
          <small>
            {tr("Buy", "买入")} {counts.buys} · {tr("Sell", "卖出")} {counts.sells}
          </small>
          <small>
            {tr("Max drawdown")} {run.drawdown.toFixed(2)}%
          </small>
        </span>
      )}
    </button>
  );
}

export function Experiments({
  data,
  query,
  open,
  draft,
}: {
  data: Studio;
  query: string;
  open: (t: Trial) => void;
  draft: (text: string) => void;
}) {
  const tr = useText();

  const [filter, setFilter] = useState<Outcome>("all");
  const options = [
    ["all", tr("All", "全部")],
    ["profit", tr("Profit", "盈利")],
    ["loss", tr("Loss", "亏损")],
    ["flat", tr("Break-even", "持平")],
  ] as const;
  const list = data.trials.filter(
    (t) =>
      matchesOutcome(t, filter) &&
      [trialTitle(t), tr(trialTitle(t)), t.idea, tr(t.idea), t.rule?.symbol]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  return (
    <div className="studio stack">
      <section className="lab-list">
        <div className="backtest-tools">
          <div className="view-tabs" role="group" aria-label={tr("Net P&L", "净盈亏")}>
            {options.map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={filter === value}
                onClick={() => setFilter(value)}
              >
                {label}
              </button>
            ))}
          </div>
          <div
            className="backtest-rules"
            role="group"
            aria-label={tr("Backtest drafts", "回测草稿")}
          >
            <small>{tr("Try a rule", "选择规则")}</small>
            {backtestRules(tr).map((rule) => (
              <button
                key={rule.title}
                className="secondary"
                type="button"
                title={rule.trigger}
                aria-description={tr("Open a new AI draft", "打开新对话草稿")}
                onClick={() => draft(rule.draft)}
              >
                {rule.title} <ArrowUpRight size={14} aria-hidden />
              </button>
            ))}
          </div>
        </div>
        <div className="experiment-cards">
          {list.map((t) => (
            <ExperimentCard key={t.id} trial={t} open={open} />
          ))}
        </div>
        {!list.length && (
          <p className="empty">
            {query || filter !== "all"
              ? tr("No matches", "没有匹配的记录")
              : tr("Ask PingAI to backtest a strategy.", "请在对话中让 PingAI 回测策略。")}
          </p>
        )}
      </section>
    </div>
  );
}

export function TrialReport({ t }: { t: Trial }) {
  const tr = useText();
  const { run, candles } = trialTape(t);
  const pnl = closingPnL(run.points, candles);
  const { buys, sells } = tradeCounts(run, t.remote?.plan.side === "short");
  const dates =
    candles[0]?.date && candles.at(-1)?.date
      ? candles[0].date + " – " + candles.at(-1)?.date
      : tr(periodName(t.window), t.window + " 天");
  const excluded = tr("Excluded", "不计入");
  const amount = t.remote?.plan.amount ?? t.rule?.amount;
  const metrics = [
    [
      tr("Net P&L", "净盈亏"),
      money(run.net, true),
      run.net < 0 ? "neg" : run.net > 0 ? "pos" : undefined,
    ],
    [tr("Return", "收益率"), t.capital > 0 ? ((run.net / t.capital) * 100).toFixed(2) + "%" : "—"],
    [tr("Max drawdown", "最大回撤"), run.drawdown.toFixed(2) + "%"],
    [tr("B · Buys", "B · 买入"), buys, "pos"],
    [tr("S · Sells", "S · 卖出"), sells, "neg"],
    [tr("Open lots", "未平仓"), run.open],
    [tr("Period", "区间"), dates, undefined, true],
    [tr("Data source", "行情来源"), t.remote ? dataName(t.remote.plan) : "—", undefined, true],
    [tr("Skipped for cash", "资金不足跳过"), run.skipped ?? "—"],
    [
      tr("Entry pending", "入场挂起"),
      run.pending == null ? "—" : run.pending ? tr("Yes", "是") : tr("No", "否"),
    ],
    [tr("Starting cash", "初始资金"), t.capital > 0 ? money(t.capital) : "—"],
    [tr("Per entry", "每次入场"), amount != null && Number.isFinite(amount) ? money(amount) : "—"],
    [
      tr("Holding period", "持仓期"),
      t.hold > 0
        ? tr(t.hold + (t.hold === 1 ? " session" : " sessions"), t.hold + " 个交易日")
        : "—",
    ],
    [tr("Valuation", "期末估值"), tr("Last close", "最后收盘价")],
    [tr("Fees & slippage", "费用与滑点"), excluded],
    [tr("Dividends", "股息"), excluded],
  ] as const;
  return (
    <div className="trial-report">
      <div className="line">
        <b>{tr("Backtest P&L")}</b>
      </div>
      <table className="report-metrics" aria-label={tr("Backtest results", "回测结果")}>
        <tbody>
          {metrics.map(([label, value, tone, wide]) => (
            <tr key={label} className={wide ? "wide-metric" : undefined}>
              <th scope="row">{label}</th>
              <td className={tone}>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="report-charts">
        {!pnl &&
          (run.points?.length > 1 && run.points.every(Number.isFinite) ? (
            <>
              {candles.length > 0 && (
                <small role="status">
                  {tr(
                    "The series have different lengths. Daily P&L cannot be matched.",
                    "数据长度不一致，无法逐日对应盈亏。",
                  )}
                </small>
              )}
              <Plot
                points={run.points}
                period="30D"
                asOf={0}
                compact
                chartLabel={tr("Backtest P&L", "回测盈亏")}
                sampleDays={run.points.length - 1}
              />
            </>
          ) : (
            <small>{tr("No P&L history saved", "未保存盈亏曲线")}</small>
          ))}
        {candles.length ? (
          <TradeChart
            symbol={t.remote?.plan.symbol ?? t.rule?.symbol ?? ""}
            candles={candles}
            pnl={pnl}
          />
        ) : (
          <small>{tr("No candles saved", "未保存蜡烛图数据")}</small>
        )}
      </div>
    </div>
  );
}
