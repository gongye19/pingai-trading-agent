import { useText } from "./language";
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
import { instrument, type Data, type Item, type Strategy, money } from "../lib/demo";
import { Coin } from "./art";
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
  const tr = useText();
  return (
    <div className="section-title line">
      <h2>{title}</h2>
      {action && (
        <button onClick={action} className="subtle">
          {tr(caption)} <ArrowRight />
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
  full = false,
}: {
  strategies: Strategy[];
  go: (url: string) => void;
  full?: boolean;
}) {
  const tr = useText();
  return (
    <div className={"strategy-table " + (full ? "full" : "")}>
      <div className="s-row col-label">
        <span>{tr("Strategy")}</span>
        <span>{tr("Status")}</span>
        <span>{tr("30D trend")}</span>
        <span>{tr("Net P&L")}</span>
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
      {strategies.length === 0 && <p className="empty">{tr("No strategies in this view.")}</p>}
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
  const tr = useText();
  return (
    <div className="events">
      {events.map((e) => {
        const Icon = eventIcons[e.kind];
        return (
          <button key={e.id} onClick={() => select(e)} className="event" data-unread={!e.seen}>
            <span className={"event-icon " + e.kind}>
              <Icon size={17} />
            </span>
            <span>
              <b>{tr(e.title)}</b>
              <small>
                {e.actor === "ai"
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
            <time>{tr(e.time)}</time>
          </button>
        );
      })}
      {!events.length && <p className="empty">{tr("No activity yet.")}</p>}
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
  const tr = useText();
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
        disabled={large && !value.trim()}
      >
        <ArrowUp size={18} />
      </button>
    </form>
  );
}
