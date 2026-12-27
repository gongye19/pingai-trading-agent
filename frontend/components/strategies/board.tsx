import { useState, type ReactNode } from "react";
import { Archive, ArrowRight, FlaskConical, Layers } from "lucide-react";
import { WorkCard, useOps, workStates } from "../operations/operations";
import { Sheet } from "../workspace/panels";
import { useText } from "../shared/language";
import { Coin } from "../shared/art";
import { TicketValue } from "../shared/trend";
import {
  ledgerNet,
  managementBoard,
  reviewBlock,
  strategyBoard,
  type ProfitFilter,
  type ManagementMode,
} from "../../lib/strategies/strategy-board";
import type { Trial } from "../../lib/local/studio";
import type { WorkItem } from "../../lib/api/operations";
import { RunningStrategies } from "./running-strategies";
import { StrategyAdvisor } from "./advisor";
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

  const state = item?.state ?? "completed";
  const status = !item
    ? tr("Completed", "已完成")
    : state === "active"
      ? blocked
        ? tr("Orders blocked", "已阻止送单")
        : tr("Running", "运行中")
      : state === "cancelled"
        ? tr("Archived", "已归档")
        : workStates[state]
          ? tr(...workStates[state])
          : state;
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
      aria-haspopup={trial ? undefined : "dialog"}
      title={
        trial
          ? tr("Open backtest report", "查看回测报告")
          : tr("Open strategy details", "查看策略详情")
      }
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
        net={item ? ledgerNet(item) : trial?.result?.net}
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
  const [view, setView] = useState<"manage" | "running">("manage");
  const [mode, setMode] = useState<ManagementMode>("testnet");
  const [profit, setProfit] = useState<ProfitFilter>("all");
  const [moving, move] = useState<string>();
  const board = strategyBoard(trials, ops.items, query);
  const { experiments, current, archived } = managementBoard(board, mode, profit);
  const hasLegacy = [...board.current, ...board.archived].some((item) => !item.spec.executionMode);
  const modeLabel =
    mode === "simulation"
      ? tr("Simulation", "仅模拟")
      : mode === "legacy"
        ? tr("Unverified mode", "模式未核实")
        : "Testnet";
  const unavailable = !ops.enabled || ops.offline || ops.loading;
  const trial = board.experiments.find((t) => t.id === moving);
  const strategy = [...board.current, ...board.archived].find((i) => i.id === selected);
  const cards = (items: WorkItem[]) =>
    items.map((item) => <StrategyTicket key={item.id} item={item} open={() => select(item.id)} />);
  const noMatch = tr("No matches", "没有匹配的记录");
  return (
    <div className="strategy-view">
      <div className="strategy-tools line">
        <div className="view-tabs" role="group" aria-label={tr("Strategies", "策略")}>
          <button aria-pressed={view === "manage"} onClick={() => setView("manage")}>
            {tr("Manage", "管理")}
          </button>
          <button aria-pressed={view === "running"} onClick={() => setView("running")}>
            {tr("Running", "运行中")}
          </button>
        </div>
        {view === "manage" && (
          <div className="strategy-filters">
            <select
              value={mode}
              aria-label={tr("Tracking ledger", "跟踪账本")}
              onChange={(e) => setMode(e.target.value as ManagementMode)}
            >
              <option value="testnet">Testnet</option>
              <option value="simulation">{tr("Simulation only", "仅模拟")}</option>
              {(hasLegacy || mode === "legacy") && (
                <option value="legacy">{tr("Unverified mode", "模式未核实")}</option>
              )}
            </select>
            <div className="view-tabs" role="group" aria-label={tr("Profit and loss", "盈亏")}>
              <button aria-pressed={profit === "all"} onClick={() => setProfit("all")}>
                {tr("All", "全部")}
              </button>
              <button aria-pressed={profit === "profit"} onClick={() => setProfit("profit")}>
                {tr("Profit", "盈利")}
              </button>
              <button aria-pressed={profit === "loss"} onClick={() => setProfit("loss")}>
                {tr("Loss", "亏损")}
              </button>
            </div>
          </div>
        )}
      </div>
      {view === "running" ? (
        <RunningStrategies query={query} />
      ) : (
        <>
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
                    query || profit !== "all"
                      ? noMatch
                      : tr(
                          "Completed backtests with fills appear here.",
                          "完成并有成交的策略回测会显示在这里。",
                        )
                  }
                >
                  {!!experiments.length && (
                    <small className="strategy-hint">
                      {tr(
                        "Move or drag to ask AI. Uses AI quota.",
                        "点击移动或拖入中列询问 AI，会使用 AI 额度。",
                      )}
                    </small>
                  )}
                  {experiments.map((t) => (
                    <div className="candidate-entry" key={t.id}>
                      <StrategyTicket
                        trial={t}
                        open={() => go("experiment/" + t.id + "/board")}
                        onDrag={
                          unavailable
                            ? undefined
                            : (id) => {
                                drag(id);
                                if (!id) hover(false);
                              }
                        }
                      />
                      <button
                        className="move-strategy"
                        disabled={unavailable}
                        aria-haspopup="dialog"
                        onClick={() => move(t.id)}
                      >
                        {tr("Move · Ask AI", "移动 · 询问 AI")} <ArrowRight size={15} />
                      </button>
                    </div>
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
                    move(id);
                }}
              >
                <Lane
                  icon={<Layers size={16} />}
                  title={modeLabel}
                  count={current.length}
                  empty={query || profit !== "all" ? noMatch : tr("No strategies yet", "暂无策略")}
                >
                  {cards(current)}
                </Lane>
              </section>
              <section className="strategy-lane">
                <Lane
                  icon={<Archive size={16} />}
                  title={tr("Archived", "已归档")}
                  count={archived.length}
                  empty={
                    query || profit !== "all"
                      ? noMatch
                      : tr("No archived strategies", "暂无归档策略")
                  }
                >
                  {cards(archived)}
                </Lane>
              </section>
            </div>
          )}
          {strategy && (
            <Sheet title={tr("Strategy details", "策略详情")} close={() => select(undefined)}>
              <div className="sheet-body stack strategy-detail">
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
            <Sheet
              title={tr("AI strategy advisor", "AI 策略顾问")}
              center
              close={() => move(undefined)}
            >
              <StrategyAdvisor
                trial={trial}
                key={trial.id}
                report={() => go("experiment/" + trial.id + "/board")}
                done={(mode) => {
                  move(undefined);
                  setMode(mode);
                  setProfit("all");
                }}
              />
            </Sheet>
          )}
        </>
      )}
    </div>
  );
}
