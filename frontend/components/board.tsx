import { useState, type ReactNode } from "react";
import { Archive, ArrowUpRight, FlaskConical, GripVertical, Layers, Radio } from "lucide-react";
import { ForwardForm, WorkCard, useOps } from "./operations";
import { Sheet } from "./panels";
import { useText } from "./language";
import { Coin } from "./art";
import { TicketValue } from "./trend";
import { reviewBlock, strategyBoard } from "../lib/strategy-board";
import type { Trial } from "../lib/studio";
import type { WorkItem } from "../lib/operations";
import "./strategy-board.css";

function Lane({
  icon,
  title,
  count,
  empty,
  children,
}: {
  icon: ReactNode;
  title: string;
  count: number;
  empty: string;
  children: ReactNode;
}) {
  return (
    <>
      <h2>
        {icon}
        {title}
        <span>{count}</span>
      </h2>
      {children}
      {!count && <p className="lane-empty">{empty}</p>}
    </>
  );
}

function Summary({ running }: { running: WorkItem[] }) {
  const tr = useText(),
    { address } = useOps();
  return (
    <section className="running-summary card">
      <h2>
        <Radio size={17} />
        {tr("Running strategies", "正在运行的策略")}
        <span>{running.length}</span>
      </h2>
      {running.length ? (
        running.map(({ id, spec: s, due, error }) => (
          <button key={id} onClick={() => document.getElementById("work-" + id)?.focus()}>
            <strong>{s.name || s.symbol}</strong>
            <span>
              {s.executionMode === "testnet"
                ? s.account === null
                  ? tr("Testnet · Observation only", "Testnet · 仅观察")
                  : "Testnet"
                : s.executionMode === "simulation"
                  ? tr("Simulation only · No orders", "仅模拟 · 不会送单")
                  : tr("Mode unverified", "模式未核实")}
            </span>
            <span>
              {s.symbol} · {tr("Per order", "每笔")} ${s.amount}
            </span>
            <small>
              {reviewBlock(s, address, tr) ||
                error ||
                tr("Running · Next check", "运行中 · 下次检查") +
                  " " +
                  new Date(due).toLocaleString()}
            </small>
            <ArrowUpRight size={15} />
          </button>
        ))
      ) : (
        <small>{tr("No running strategies", "暂无运行中的策略")}</small>
      )}
    </section>
  );
}

export function StrategyBoard({
  trials,
  query,
  go,
}: {
  trials: Trial[];
  query: string;
  go: (path: string) => void;
}) {
  const tr = useText(),
    ops = useOps();
  const [selected, select] = useState<string>();
  const [dragging, drag] = useState<string>();
  const [over, hover] = useState(false);
  const { experiments, running, current, archived } = strategyBoard(trials, ops.items, query);
  const unavailable = !ops.enabled || ops.offline || ops.loading;
  const trial = experiments.find((t) => t.id === selected);
  const cards = (items: WorkItem[]) =>
    items.map((item) => (
      <WorkCard
        key={item.id}
        compact
        item={item}
        go={
          trials.some((t) => t.id === item.source_id)
            ? () => go("experiment/" + item.source_id + "/board")
            : undefined
        }
      />
    ));
  const noMatch = tr("No matches", "没有匹配的记录");
  return (
    <div className="strategy-view">
      {(!ops.enabled || ops.offline) && (
        <div role="alert">
          {tr("Workspace offline. Updates are unavailable.", "工作区离线，暂时无法更新。")}{" "}
          {ops.enabled && (
            <button className="subtle" onClick={() => void ops.refresh()}>
              {tr("Retry", "重试")}
            </button>
          )}
        </div>
      )}
      {ops.loading ? (
        <p role="status">{tr("Loading…", "加载中…")}</p>
      ) : (
        <>
          <Summary running={running} />
          <div className="strategy-columns">
            <section className="strategy-lane">
              <Lane
                icon={<FlaskConical size={16} />}
                title={tr("Experiments", "实验")}
                count={experiments.length}
                empty={
                  query
                    ? noMatch
                    : tr(
                        "Completed backtests with fills appear here.",
                        "完成并有成交的策略回测会显示在这里。",
                      )
                }
              >
                {experiments.map((t) => (
                  <article
                    key={t.id}
                    className="candidate card"
                    draggable={!unavailable}
                    onDragStart={(e) => {
                      e.dataTransfer.effectAllowed = "move";
                      e.dataTransfer.setData("application/x-pingai-experiment", t.id);
                      drag(t.id);
                    }}
                    onDragEnd={() => {
                      drag(undefined);
                      hover(false);
                    }}
                  >
                    <div className="ticket-asset">
                      <Coin asset={t.remote!.plan.symbol} size={26} />
                      {t.remote!.plan.symbol}
                      <GripVertical size={16} />
                    </div>
                    <strong className="ticket-name">{t.remote!.plan.name}</strong>
                    <TicketValue
                      label={tr("Backtest P&L", "回测盈亏")}
                      net={t.result!.net}
                      points={t.result!.points}
                    />
                    <div className="ticket-meta">
                      <span>{tr("Completed", "已完成")}</span>
                      <small>
                        {t.window} {tr("days", "天")} · {t.result!.fills.length}{" "}
                        {tr(t.result!.fills.length === 1 ? "buy" : "buys", "次买入")}
                      </small>
                    </div>
                    <div className="actions start">
                      <button
                        className="secondary"
                        disabled={unavailable}
                        onClick={() => select(t.id)}
                      >
                        {tr("Review publication", "复核发布")}
                      </button>
                      <button
                        className="subtle"
                        onClick={() => go("experiment/" + t.id + "/board")}
                      >
                        {tr("Report", "报告")} <ArrowUpRight size={14} />
                      </button>
                    </div>
                  </article>
                ))}
              </Lane>
            </section>
            <section
              className="strategy-lane testnet-lane"
              data-over={over}
              onDragOver={(e) => {
                if (!dragging || unavailable) return;
                e.preventDefault();
                e.dataTransfer.dropEffect = "move";
                hover(true);
              }}
              onDragLeave={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) hover(false);
              }}
              onDrop={(e) => {
                e.preventDefault();
                hover(false);
                drag(undefined);
                const id = e.dataTransfer.getData("application/x-pingai-experiment");
                if (!unavailable && id === dragging && experiments.some((t) => t.id === id))
                  select(id);
              }}
            >
              <Lane
                icon={<Layers size={16} />}
                title={tr("Testnet & simulations", "Testnet 模拟盘")}
                count={current.length}
                empty={
                  query
                    ? noMatch
                    : tr(
                        "Drop an experiment here or choose Review publication to check its mode.",
                        "将实验拖到这里，或选择「复核发布」检查模式。",
                      )
                }
              >
                <small>
                  {ops.signing
                    ? tr(
                        "Signing enabled · Eligible signals may submit Testnet orders.",
                        "签名已启用，满足条件可提交测试网订单。",
                      )
                    : tr(
                        "Signing disabled · No Testnet orders.",
                        "签名未启用，不会提交测试网订单。",
                      )}
                </small>
                {cards(current)}
              </Lane>
            </section>
            <section className="strategy-lane">
              <Lane
                icon={<Archive size={16} />}
                title={tr("Archived", "已归档")}
                count={archived.length}
                empty={query ? noMatch : tr("No archived strategies", "暂无归档策略")}
              >
                {cards(archived)}
              </Lane>
            </section>
          </div>
        </>
      )}
      {trial && (
        <Sheet title={tr("Review publication", "复核发布")} center close={() => select(undefined)}>
          <div className="sheet-body stack">
            <p>
              {tr(
                "Preview the amounts and server-selected mode. Only confirmation starts tracking.",
                "预览金额与服务端确定的模式，确认后才会启动跟踪。",
              )}
            </p>
            <ForwardForm trial={trial} key={trial.id} done={() => select(undefined)} />
          </div>
        </Sheet>
      )}
    </div>
  );
}
