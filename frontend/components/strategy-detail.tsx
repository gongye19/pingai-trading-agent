import { ArrowRight, CirclePause, Pencil, Play } from "lucide-react";
import { instrument, isStock, label, markets, money, type Item, type Market } from "../lib/demo";
import type { Order } from "../lib/accounts";
import { describe, newTrial, type Paper, type Studio, type Trial } from "../lib/studio";
import { Coin } from "./art";
import { TrialReport } from "./experiments";
import { useText } from "./language";
import { Events, Heading, Status } from "./overview";
import { Performance, Replay } from "./performance";

// A local paper strategy: rule, simulated performance, its source backtest and activity.
export function StrategyDetail({
  strategy: current,
  source,
  paperFill,
  data,
  asOf,
  market,
  go,
  experiment,
  toggle,
  previewFill,
  select,
}: {
  strategy: Paper;
  source?: Trial;
  paperFill?: Order;
  data: Studio;
  asOf: number;
  market: Market;
  go: (to: string) => void;
  experiment: (t: Trial) => void;
  toggle: () => void;
  previewFill: (s: Paper) => void;
  select: (e: Item) => void;
}) {
  const tr = useText();
  const config = markets[market];
  return (
    <>
      <div className="line detail-title">
        <div className="entity">
          <Coin asset={current.symbol} size={42} />
          <span>
            <h1>{current.name}</h1>
            {source?.noteId && data.notes.some((n) => n.id === source.noteId) && (
              <button className="subtle" onClick={() => go("notebook/" + source.noteId)}>
                {tr("Source note", "来源笔记")}
              </button>
            )}
            <small>
              {instrument(current.symbol)} · v{current.version} ·{" "}
              {isStock(current.symbol)
                ? tr("Local replay", "本地回放")
                : tr("Paper · Testnet disconnected", "模拟盘 · Testnet 未连接")}
            </small>
          </span>
          {current.archived ? (
            <span className="tag">{tr("Archived", "已废弃")}</span>
          ) : (
            <Status active={current.active} />
          )}
        </div>
        <div className="actions">
          <button
            className="secondary"
            onClick={() => {
              if (source) experiment({ ...source, id: "", state: "Draft", parent: source.id });
              else
                experiment({
                  ...newTrial(
                    "Buy " +
                      current.symbol +
                      " when it " +
                      current.direction +
                      " " +
                      current.pct +
                      "% from the session open.",
                    market === "stocks",
                  ),
                  basis: "Session open",
                  rule: current,
                  window: 30,
                  hold: 0,
                });
            }}
          >
            <Pencil /> {tr("Revise in lab")}
          </button>
          <button
            disabled={current.archived}
            data-toggle-strategy={current.id}
            className="secondary"
            onClick={toggle}
          >
            {current.active ? <CirclePause /> : <Play />}
            {current.active ? tr("Pause") : tr("Resume")}
          </button>
        </div>
      </div>
      <div className="dashboard detail">
        <Performance key={current.id} strategies={[current]} asOf={asOf} seed={current.seed} />
        <section className="card padded stack">
          <h2>{tr("Entry rule")}</h2>
          <p className="rule">
            {source
              ? tr(describe(source))
              : tr(label(current)) + tr(" from the day open", "，相对开盘价")}{" "}
            {tr("· Buy")} <b>{money(current.amount)}</b>.
          </p>
          <div className="summary">
            <div>
              <span>{tr("Evaluate")}</span>
              {source ? tr("Session close") : tr("Hourly close")}
            </div>
            <div>
              <span>{tr("Entry limit")}</span>
              {tr("Once per day")}
            </div>
            <div>
              <span>{tr("Rule time zone")}</span>
              {tr(config.zone)}
            </div>
            <div>
              <span>{tr("Duration")}</span>
              {source ? tr("Paper preview") : current.today ? tr("Today") : tr("30 days")}
            </div>
          </div>
        </section>
        <section className="card padded">
          {source ? (
            <>
              <button className="subtle source-btn" onClick={() => experiment(source)}>
                {tr("View source experiment")} <ArrowRight />
              </button>
              <p className="hint">
                {tr("Local paper capital", "本地模拟本金")} ·{" "}
                {money(current.capital ?? source.capital)} ·{" "}
                {paperFill
                  ? tr("Sample fill", "示例成交") + " " + paperFill.id
                  : tr("No paper fills yet", "暂无模拟成交")}
              </p>
              <div className="actions start">
                {!paperFill && current.active && !current.archived && (
                  <button className="secondary" onClick={() => previewFill(current)}>
                    {tr("Simulate one fill", "模拟一次成交")}
                  </button>
                )}
                <button className="subtle" onClick={() => go("accounts")}>
                  {tr("Trading accounts")}
                  <ArrowRight size={14} />
                </button>
              </div>
              <h2>{tr("Source backtest", "原始回测")}</h2>
              <TrialReport key={source.id} t={source} />
            </>
          ) : (
            <Replay rule={current} asOf={asOf} />
          )}
        </section>
        <section className="card">
          <Heading title={tr("Strategy activity")} />
          <Events
            data={data}
            events={data.events.filter((e) => e.strategy === current.id)}
            select={select}
          />
        </section>
      </div>
    </>
  );
}
