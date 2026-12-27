import { useState, type ReactNode } from "react";
import { Archive, ArrowUpRight, FlaskConical, Layers } from "lucide-react";
import { ForwardForm, WorkCard, useOps, workStates } from "../operations/operations";
import { Sheet } from "../workspace/panels";
import { useText } from "../shared/language";
import { Coin } from "../shared/art";
import { TicketValue } from "../shared/trend";
import { reviewBlock, strategyBoard } from "../../lib/strategies/strategy-board";
import type { Trial } from "../../lib/local/studio";
import type { WorkItem } from "../../lib/api/operations";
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

function StrategyTicket({
  item,
  trial,
  open,
  onDrag,
}: {
  item?: WorkItem;
  trial?: Trial;
  open: () => void;
  onDrag?: (id?: string) => void;
}) {
  const tr = useText();
  const { address, agentId } = useOps();
  const spec = item?.spec;
  const plan = trial?.remote?.plan;
  const symbol = spec?.symbol ?? plan?.symbol;
  const mode = spec?.executionMode;
  const simulated = mode === "simulation";
  const testnet = mode === "testnet";
  const blocked = spec && reviewBlock(spec, address, tr, agentId);
  const amount = simulated ? item?.result.net : testnet ? item?.testnet?.net : undefined;
  const state = item?.state ?? "completed";
  const status = !item
    ? tr("Completed", "已完成")
    : state === "active"
      ? blocked
        ? tr("Orders blocked", "已阻止送单")
        : tr("Running", "运行中")
      : state === "cancelled"
        ? tr("Archived", "已归档")
        : tr(...workStates[state]);
  const modeLabel = trial
    ? tr("Backtest", "回测")
    : simulated
      ? tr("Simulation only", "仅模拟")
      : testnet
        ? spec?.account === null
          ? tr("Observation only", "仅观察")
          : "Testnet"
        : tr("Mode unverified", "模式未核实");
  return (
    <button
      type="button"
      className={"card strategy-ticket" + (trial ? " candidate" : "")}
      id={item && "work-" + item.id}
      aria-haspopup="dialog"
      data-state={state}
      draggable={!!onDrag}
      onDragStart={(e) => {
        if (!onDrag || !trial) return;
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("application/x-pingai-experiment", trial.id);
        onDrag(trial.id);
      }}
      onDragEnd={() => onDrag?.()}
      onClick={open}
    >
      <span className="ticket-asset">
        {symbol && <Coin asset={symbol} size={26} />}
        <b>{symbol}</b>
        <small>{modeLabel}</small>
      </span>
      <strong className="ticket-name">{spec?.name || plan?.name || symbol}</strong>
      <TicketValue
        label={
          trial
            ? tr("Backtest P&L", "回测盈亏")
            : simulated
              ? tr("Simulated P&L", "模拟盈亏")
              : testnet
                ? tr("Testnet gross P&L", "测试网毛盈亏")
                : tr("P&L", "盈亏")
        }
        net={trial ? trial.result?.net : amount == null ? undefined : Number(amount)}
        points={
          trial
            ? trial.result?.points
            : simulated
              ? item?.result.points?.map((x) => x[1])
              : undefined
        }
      />
      <span className="ticket-meta">
        <span>{status}</span>
        <small>
          {trial
            ? trial.window + tr(" days", " 天")
            : tr("Per order", "每笔") + " " + (spec?.amount == null ? "—" : "$" + spec.amount)}
        </small>
      </span>
    </button>
  );
}

export function StrategyBoard({
  focus,
  trials,
  query,
  go,
}: {
  focus?: string;
  trials: Trial[];
  query: string;
  go: (path: string) => void;
}) {
  const tr = useText(),
    ops = useOps();
  const [selected, select] = useState<string | undefined>(
    focus?.replace(/^work-/, "") || undefined,
  );
  const [dragging, drag] = useState<string>();
  const [over, hover] = useState(false);
  const { experiments, current, archived } = strategyBoard(trials, ops.items, query);
  const unavailable = !ops.enabled || ops.offline || ops.loading;
  const trial = experiments.find((t) => t.id === selected);
  const strategy = [...current, ...archived].find((i) => i.id === selected);
  const cards = (items: WorkItem[]) =>
    items.map((item) => <StrategyTicket key={item.id} item={item} open={() => select(item.id)} />);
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
                <StrategyTicket
                  key={t.id}
                  trial={t}
                  open={() => select(t.id)}
                  onDrag={
                    unavailable
                      ? undefined
                      : (id) => {
                          drag(id);
                          if (!id) hover(false);
                        }
                  }
                />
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
              title="Testnet"
              count={current.length}
              empty={query ? noMatch : tr("No strategies yet", "暂无策略")}
            >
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
      )}
      {strategy && (
        <Sheet title={tr("Strategy details", "策略详情")} close={() => select(undefined)}>
          <div className="sheet-body stack">
            <WorkCard
              item={strategy}
              go={
                trials.some((t) => t.id === strategy.source_id)
                  ? () => go("experiment/" + strategy.source_id + "/board")
                  : undefined
              }
            />
          </div>
        </Sheet>
      )}
      {trial && (
        <Sheet title={tr("Review publication", "复核发布")} center close={() => select(undefined)}>
          <div className="sheet-body stack">
            <div className="line">
              <strong>
                {trial.remote?.plan.symbol} · {trial.window} {tr("days", "天")}
              </strong>
              <button className="subtle" onClick={() => go("experiment/" + trial.id + "/board")}>
                {tr("Report", "报告")} <ArrowUpRight size={14} />
              </button>
            </div>
            <ForwardForm trial={trial} key={trial.id} done={() => select(undefined)} />
          </div>
        </Sheet>
      )}
    </div>
  );
}
