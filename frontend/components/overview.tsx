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
  Sparkles,
} from "lucide-react";
import {
  markets,
  instrument,
  type Market,
  type Data,
  type Item,
  type Strategy,
  money,
} from "../lib/demo";
import { Coin, Landscape } from "./art";
import { Sparkline } from "./performance";

export function Heading({
  title,
  action,
  caption = "View all",
}: {
  title: string;
  action?: () => void;
  caption?: string;
}) {
  return (
    <div className="section-title line">
      <h2>{title}</h2>
      {action && (
        <button onClick={action} className="subtle">
          {caption} <ArrowRight />
        </button>
      )}
    </div>
  );
}

export function Status({ active }: { active: boolean }) {
  return (
    <span className={"status " + (active ? "running" : "paused")}>
      <i />
      {active ? "Running" : "Paused"}
    </span>
  );
}

export function Strategies({
  strategies,
  go,
  full = false,
}: {
  strategies: Strategy[];
  go: (url: string) => void;
  full?: boolean;
}) {
  return (
    <div className={"strategy-table " + (full ? "full" : "")}>
      <div className="s-row col-label">
        <span>Strategy</span>
        <span>Status</span>
        <span>30D trend</span>
        <span>Net P&L</span>
        <span />
      </div>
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
            {s.pnl !== null ? <Sparkline value={s.pnl} seed={s.seed} /> : <small>No fills</small>}
          </span>
          <strong className={s.pnl === null ? "" : s.pnl >= 0 ? "pos" : "neg"}>
            {s.pnl === null ? "—" : money(s.pnl, true)}
          </strong>
          <ChevronRight className="chev" />
        </button>
      ))}
      {strategies.length === 0 && <p className="empty">No strategies in this view.</p>}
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
              <b>{e.title}</b>
              <small>
                {data.strategies.find((s) => s.id === e.strategy)?.name ??
                  (e.kind === "note"
                    ? "Notebook"
                    : e.title.startsWith("Experiment")
                      ? "Experiments"
                      : e.kind === "signal"
                        ? "Signals"
                        : "Strategies")}
              </small>
            </span>
            <time>{e.time}</time>
          </button>
        );
      })}
      {!events.length && <p className="empty">No activity yet.</p>}
    </div>
  );
}

export function Composer({
  ask,
  placeholder = "Ask PingAI…",
  large = false,
}: {
  ask: (text: string) => void;
  placeholder?: string;
  large?: boolean;
}) {
  const [value, set] = useState("");
  return (
    <form
      className={"composer " + (large ? "large" : "")}
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) {
          ask(value.trim());
          set("");
        } else if (!large) ask("");
      }}
    >
      <textarea
        rows={large ? 3 : 1}
        maxLength={1500}
        aria-label="Ask PingAI"
        value={value}
        onChange={(e) => set(e.target.value)}
        placeholder={placeholder}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            e.currentTarget.form?.requestSubmit();
          }
        }}
      />
      <button
        aria-label={value.trim() ? "Send idea" : "Open AI workspace"}
        disabled={large && !value.trim()}
      >
        <ArrowUp size={18} />
      </button>
    </form>
  );
}

export function Brief({
  market,
  data,
  ask,
  open,
}: {
  market: Market;
  data: Data & { jobs?: { active: boolean }[] };
  ask: (q: string) => void;
  open: () => void;
}) {
  const active = data.strategies.filter((s) => s.active).length;
  const best = data.strategies.reduce((a, b) => ((a.pnl ?? 0) > (b.pnl ?? 0) ? a : b));
  return (
    <section className="card brief">
      <div className="brief-art">
        <Landscape />
        <h2>
          <Sparkles size={18} /> Daily brief
        </h2>
      </div>
      <div className="brief-content">
        <p>
          <b>{best.name}</b> leads your portfolio with{" "}
          <strong className="pos">{money(best.pnl ?? 0, true)}</strong> in net gains.
        </p>
        <p>
          {active} of {data.strategies.length} strategies are running.{" "}
          {data.signals.filter((s) => s.active).length +
            (data.jobs?.filter((j) => j.active).length ?? 0)}{" "}
          signals tracked.
        </p>
        <p>
          {markets[market].highlight} hit its daily buy limit, so the latest signal didn’t open a new
          position.
        </p>
        <button className="brief-link" onClick={open}>
          Read full brief <ArrowRight size={15} />
        </button>
        <Composer ask={ask} placeholder="Ask about your portfolio…" />
      </div>
    </section>
  );
}
