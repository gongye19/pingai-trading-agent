import { useText, useTime } from "../shared/language";
import { useState } from "react";
import {
  ArrowRight,
  ArrowUp,
  ArrowDownLeft,
  BellRing,
  ChevronRight,
  CirclePause,
  FileText,
  SlidersHorizontal,
} from "lucide-react";
import { instrument, type Asset, type Data, type Item, type Strategy, money } from "../../lib/local/demo";
import { itemName, type WorkItem } from "../../lib/api/operations";
import { isoTime } from "../../lib/workspace/events";
import { Coin } from "../shared/art";
import { Sparkline } from "../shared/performance";

export function Heading({ title, action }: { title: string; action?: () => void }) {
  const tr = useText();
  return (
    <div className="section-title line">
      <h2>{title}</h2>
      {action && (
        <button onClick={action} className="subtle">
          {tr("View all")} <ArrowRight />
        </button>
      )}
    </div>
  );
}

export function Status({ active }: { active: boolean }) {
  const tr = useText();
  return (
    <span className={"status " + (active ? "running" : "paused")}>
      <i />
      {active ? tr("Running") : tr("Paused")}
    </span>
  );
}

export function Strategies({
  strategies,
  go,
  server = [],
  open,
}: {
  strategies: Strategy[];
  go: (url: string) => void;
  server?: WorkItem[];
  open?: (item: WorkItem) => void;
}) {
  const tr = useText();
  return (
    <div className="strategy-table">
      <div className="s-row col-label">
        <span>{tr("Strategy")}</span>
        <span>{tr("Status")}</span>
        <span>{tr("30D trend")}</span>
        <span>{tr("Net P&L")}</span>
        <span />
      </div>
      {server.map((x) => (
        <button className="s-row" key={x.id} data-server={x.id} onClick={() => open?.(x)}>
          <span className="entity">
            <Coin asset={x.spec.symbol as Asset} size={35} />
            <span>
              <b>{itemName(x)}</b>
              <small>
                {x.spec.executionMode === "simulation"
                  ? tr("Simulation", "模拟跟踪")
                  : x.spec.executionMode === "testnet"
                    ? "Testnet"
                    : tr("Mode unverified", "模式未核实")} · {instrument(x.spec.symbol as Asset)}
              </small>
            </span>
          </span>
          <span>
            <Status active={x.state === "active"} />
          </span>
          <span>
            <small>{tr("Simulated", "模拟账本")}</small>
          </span>
          <strong
            className={x.result.net == null ? "" : Number(x.result.net) >= 0 ? "pos" : "neg"}
          >
            {x.result.net == null ? "—" : money(Number(x.result.net), true)}
          </strong>
          <ChevronRight className="chev" />
        </button>
      ))}
      {strategies.map((s) => (
        <button className="s-row" key={s.id} onClick={() => go("strategy/" + s.id)}>
          <span className="entity">
            <Coin asset={s.symbol} size={35} />
            <span>
              <b>{s.name}</b>
              <small>{instrument(s.symbol)}</small>
            </span>
          </span>
          <span>
            <Status active={s.active} />
          </span>
          <span>
            {s.pnl !== null ? (
              <Sparkline value={s.pnl} seed={s.seed} />
            ) : (
              <small>{tr("No fills")}</small>
            )}
          </span>
          <strong className={s.pnl === null ? "" : s.pnl >= 0 ? "pos" : "neg"}>
            {s.pnl === null ? "—" : money(s.pnl, true)}
          </strong>
          <ChevronRight className="chev" />
        </button>
      ))}
      {strategies.length === 0 && !server.length && (
        <p className="empty">{tr("No strategies in this view.")}</p>
      )}
    </div>
  );
}

const eventIcons = {
  trade: ArrowDownLeft,
  signal: BellRing,
  update: SlidersHorizontal,
  note: FileText,
  pause: CirclePause,
};
export function Events({
  events,
  data,
  select,
}: {
  events: Item[];
  data: Data;
  select: (e: Item) => void;
}) {
  const tr = useText(),
    time = useTime();
  return (
    <div className="events">
      {events.map((e) => {
        const Icon = eventIcons[e.kind];
        return (
          <button key={e.id} onClick={() => select(e)} className="event">
            <span className={"event-icon " + e.kind}>
              <Icon size={17} />
            </span>
            <span>
              <b>{tr(e.title)}</b>
              <small>
                {e.sample
                  ? tr("Sample · ", "示例 · ")
                  : e.actor === "ai"
                    ? "AI · "
                    : e.actor === "user"
                      ? tr("You · ", "你 · ")
                      : tr("System · ", "系统 · ")}
                {(e.area &&
                  tr(e.area) +
                    (e.actor === "user" && ["Watchlist", "Strategies", "Experiments"].includes(e.area)
                      ? " · " + e.detail
                      : "")) ||
                  data.strategies.find((s) => s.id === e.strategy)?.name ||
                  (e.kind === "note"
                    ? tr("Notebook")
                    : e.title.startsWith("Experiment")
                      ? tr("Experiments")
                      : e.kind === "signal"
                        ? tr("Signals")
                        : tr("Strategies"))}
              </small>
            </span>
            <time dateTime={isoTime(e.time) ? e.time : undefined}>{time(e.time)}</time>
          </button>
        );
      })}
      {!events.length && <p className="empty">{tr("No records yet.", "暂无记录。")}</p>}
    </div>
  );
}

export function Composer({
  ask,
  placeholder = "Ask PingAI…",
}: {
  ask: (text: string) => void;
  placeholder?: string;
}) {
  const tr = useText();
  const [value, set] = useState("");
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) {
          ask(value.trim());
          set("");
        } else ask("");
      }}
    >
      <textarea
        rows={1}
        maxLength={1500}
        aria-label={tr("Ask PingAI")}
        value={value}
        onChange={(e) => set(e.target.value)}
        placeholder={tr(placeholder)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            e.currentTarget.form?.requestSubmit();
          }
        }}
      />
      <button
        aria-label={value.trim() ? tr("Send idea") : tr("Open AI workspace")}
      >
        <ArrowUp size={18} />
      </button>
    </form>
  );
}
