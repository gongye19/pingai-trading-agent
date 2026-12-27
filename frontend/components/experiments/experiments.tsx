import { closingPnL, tradeCounts } from "../../lib/experiments/trade-series";
import { Progress } from "../chat/run-tools";
import { TradeChart } from "./trade-chart";
import { dataName } from "../../lib/api/research";
import { useText, useTime } from "../shared/language";
import { useState } from "react";
import { FlaskConical } from "lucide-react";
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
            {t.rule?.symbol ?? tr("Research", "研究")} · {when(t.date)}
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
              <strong className={run.net < 0 ? "neg" : "pos"}>{money(run.net, true)}</strong>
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
}: {
  data: Studio;
  query: string;
  open: (t: Trial) => void;
}) {
  const tr = useText();

  const list = data.trials.filter((t) =>
    [trialTitle(t), tr(trialTitle(t)), t.idea, tr(t.idea), t.rule?.symbol]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  return (
    <div className="studio stack">
      <section className="lab-list">
        <div className="experiment-cards">
          {list.map((t) => (
            <ExperimentCard key={t.id} trial={t} open={open} />
          ))}
        </div>
        {!list.length && (
          <p className="empty">
            {query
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
  const [short, set] = useState(false);
  const window = short ? 30 : t.window;
  const { run, candles } = trialTape(t, short);
  const pnl = closingPnL(run.points, candles);
  const { buys, sells } = tradeCounts(run, t.remote?.plan.side === "short");
  const metrics = [
    [tr("Net P&L", "净盈亏"), money(run.net, true), run.net < 0 ? "neg" : "pos"],
    [tr("Return", "收益率"), t.capital > 0 ? ((run.net / t.capital) * 100).toFixed(2) + "%" : "—"],
    [tr("Max drawdown", "最大回撤"), run.drawdown.toFixed(2) + "%"],
    [tr("B · Buys", "B · 买入"), buys, "pos"],
    [tr("S · Sells", "S · 卖出"), sells, "neg"],
    [tr("Open lots", "未平仓"), run.open],
  ] as const;
  return (
    <div className="trial-report">
      <div className="line">
        <b>{tr("Backtest P&L")}</b>
        {t.window !== 30 && t.recent && (
          <div className="seg">
            {[false, true].map((s) => (
              <button
                type="button"
                key={String(s)}
                aria-pressed={short === s}
                onClick={() => set(s)}
              >
                {s ? tr("30 days") : tr(periodName(t.window), t.window + " 天")}
              </button>
            ))}
          </div>
        )}
      </div>
      <table className="report-metrics" aria-label={tr("Backtest results", "回测结果")}>
        <tbody>
          {metrics.map(([label, value, tone]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td className={tone}>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="report-charts" key={window + ":" + candles.length}>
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
      {run.fills.length === 0 && (
        <p className="hint">
          {tr("No fills in this window. Check the trigger and available cash.")}
        </p>
      )}
      {(run.skipped > 0 || run.pending) && (
        <small>
          {run.skipped} {tr("skipped for cash")} {run.pending ? tr(" · Last entry pending") : ""}
        </small>
      )}
      <small>
        {t.remote && dataName(t.remote.plan)}
        {candles[0]?.date &&
          candles.at(-1)?.date &&
          " · " + candles[0].date + " – " + candles.at(-1)?.date}
        {" · "}
        {tr(
          "No fees, slippage or dividends. Open lots marked at the last close.",
          "不计费用、滑点与股息，未平仓按最后收盘价计。",
        )}
      </small>
    </div>
  );
}
