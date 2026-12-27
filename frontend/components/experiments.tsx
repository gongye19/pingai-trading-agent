import { Progress } from "./run-tools";
import { TradeChart } from "./trade-chart";
import { dataName } from "../lib/research";
import { useText, useTime } from "./language";
import { useState } from "react";
import { FlaskConical } from "lucide-react";
import { money } from "../lib/demo";
import {
  describe,
  periodName,
  trialTape,
  trialTitle,
  type Trial,
  type Studio,
} from "../lib/studio";
import { Trend } from "./trend";
import { Coin } from "./art";
import { Plot } from "./performance";

function ExperimentCard({ trial: t, open }: { trial: Trial; open: (t: Trial) => void }) {
  const tr = useText();
  const when = useTime();
  const run = t.state === "Completed" ? t.result : undefined;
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
      {run && (
        <span className="line lab-foot">
          <small>
            {run.fills.length} {tr(run.fills.length === 1 ? "buy" : "buys", "次买入")}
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
        <h2 className="section-title">{tr("Experiment history", "实验历史")}</h2>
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
      <div className="results">
        <b className={run.net < 0 ? "neg" : "pos"}>{money(run.net, true)}</b>
        <span>
          {((run.net / t.capital) * 100).toFixed(2)}
          {tr("% return")}
        </span>
      </div>
      <div className="report-charts">
        {run.points?.length > 1 ? (
          <Plot
            key={window}
            points={run.points}
            period="30D"
            asOf={0}
            compact
            chartLabel={tr("Backtest P&L", "回测盈亏")}
            sampleDays={window}
            dates={
              candles.length && candles.every((c) => c.date)
                ? candles.map((c) => c.date!)
                : undefined
            }
          />
        ) : (
          <small>{tr("No P&L history saved", "未保存盈亏曲线")}</small>
        )}
        {candles.length ? (
          <TradeChart key={t.id + window} symbol={t.remote!.plan.symbol} candles={candles} />
        ) : (
          <small>{tr("No candles saved", "未保存蜡烛图数据")}</small>
        )}
      </div>
      <div className="stats">
        <div>
          <small>{tr("Buys")}</small>
          <b>{run.fills.length}</b>
        </div>
        <div>
          <small>{tr("Max drawdown")}</small>
          <b>{run.drawdown.toFixed(2)}%</b>
        </div>
        <div>
          <small>{tr("Open lots")}</small>
          <b>{run.open}</b>
        </div>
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
