import { useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowRight, Check, ChevronRight, CirclePause, Search, X } from "lucide-react";
import {
  assets,
  label,
  makeRule,
  money,
  marketOf,
  symbolsFor,
  type Asset,
  type Item,
  type Rule,
  type Strategy,
} from "../lib/demo";
import { Coin } from "./art";
import { trialTitle, type Studio } from "../lib/studio";

export function Sheet({
  children,
  title,
  close,
  center = false,
}: {
  children: ReactNode;
  title: string;
  close: () => void;
  center?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    const prior = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      el.close();
      document.body.style.overflow = prior;
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={center ? "center" : ""}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="sheet-inner">
        <div className="sheet-head line">
          <h2>{title}</h2>
          <button className="icon-btn" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function Conditions({ rule, set }: { rule: Rule; set: (next: Rule) => void }) {
  return (
    <>
      <label>
        Asset
        <select
          value={rule.symbol}
          onChange={(e) => {
            const symbol = e.target.value as Asset;
            set({ ...rule, symbol, name: rule.name.replace(rule.symbol, symbol) });
          }}
        >
          {symbolsFor(marketOf(rule.symbol)).map((s) => (
            <option key={s} value={s}>
              {assets[s].name} · {s}
            </option>
          ))}
        </select>
      </label>
      <div className="two-fields">
        <label>
          From day open
          <select
            value={rule.direction}
            onChange={(e) => {
              const d = e.target.value as Rule["direction"];
              set({
                ...rule,
                direction: d,
                name:
                  rule.name === makeRule(rule.symbol, rule.direction).name
                    ? makeRule(rule.symbol, d).name
                    : rule.name,
              });
            }}
          >
            <option value="drops">Drops by at least</option>
            <option value="rises">Rises by at least</option>
          </select>
        </label>
        <label>
          Change (%)
          <input
            required
            type="number"
            min="0.01"
            max="99.99"
            step="0.01"
            value={rule.pct || ""}
            onChange={(e) => set({ ...rule, pct: Number(e.target.value) })}
          />
        </label>
      </div>
    </>
  );
}

export function SignalEditor({
  initial,
  save,
  close,
}: {
  initial: Rule;
  save: (s: Rule) => void;
  close: () => void;
}) {
  const [rule, set] = useState(initial);
  return (
    <Sheet title="New price alert" close={close}>
      <form
        className="sheet-body stack"
        onSubmit={(e) => {
          e.preventDefault();
          save(rule);
        }}
      >
        <Conditions rule={rule} set={set} />
        <div className="hint">
          Track this condition independently against the demo snapshot. No orders or external
          notifications.
        </div>
        <button className="primary stretch">
          Track signal <ArrowRight />
        </button>
      </form>
    </Sheet>
  );
}

export function Confirm({
  strategy,
  apply,
  close,
}: {
  strategy: Strategy;
  apply: () => void;
  close: () => void;
}) {
  return (
    <Sheet title={strategy.active ? "Pause new entries?" : "Resume simulation?"} close={close} center>
      <div className="sheet-body stack">
        <div className="entity">
          <Coin asset={strategy.symbol} />
          <strong>
            {strategy.name} · v{strategy.version}
          </strong>
        </div>
        <p>
          {strategy.active
            ? "Existing positions and history stay visible. No new simulated entries while paused."
            : "Resume the saved rule in this workspace. No exchange orders will be placed."}
        </p>
        <div className="hint">
          {label(strategy)} · Buy {money(strategy.amount)} at most once a day
        </div>
        <div className="actions">
          <button className="secondary" onClick={close}>
            Cancel
          </button>
          <button className="primary" onClick={apply}>
            {strategy.active ? <CirclePause /> : <Check />}
            {strategy.active ? "Pause entries" : "Resume simulation"}
          </button>
        </div>
      </div>
    </Sheet>
  );
}

export function Finder({
  data,
  close,
  go,
}: {
  data: Studio;
  close: () => void;
  go: (s: string) => void;
}) {
  const [q, set] = useState("");
  const results = [
    ...data.strategies.map((s) => [s.name, "Strategy", "strategy/" + s.id]),
    ...data.jobs.map((j) => [j.title, "Signal", "job/" + j.id]),
    ...data.trials.map((t) => [trialTitle(t), "Experiment", "experiment/" + t.id]),
    ...data.signals.map((s) => [label(s), "Signal", "signals"]),
    ...data.notes.map((n) => [n.text, "Note", "notebook"]),
    ...data.events.map((e) => [e.title, "Activity", "activity"]),
  ].filter(([text, type]) => (text + " " + type).toLowerCase().includes(q.toLowerCase().trim()));
  return (
    <Sheet title="Search workspace" close={close} center>
      <div className="sheet-body stack">
        <div className="search-field">
          <Search />
          <input
            autoFocus
            aria-label="Search workspace"
            placeholder="Search strategies, signals, notes…"
            value={q}
            onChange={(e) => set(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing && results.length) {
                e.preventDefault();
                go(results[0][2]);
              }
            }}
          />
        </div>
        <div className="search-results">
          {results.map(([text, type, url], i) => (
            <button key={i} onClick={() => go(url)}>
              <span>{text}</span>
              <small>{type}</small>
              <ChevronRight />
            </button>
          ))}
          {!results.length && <p>No matches. Try a different name or asset.</p>}
        </div>
      </div>
    </Sheet>
  );
}

export function EventDetail({
  event,
  strategy,
  go,
  close,
}: {
  event: Item;
  strategy?: Strategy;
  go: (s: string) => void;
  close: () => void;
}) {
  return (
    <Sheet title={event.title} close={close}>
      <div className="sheet-body stack">
        <div className="line">
          <span className="tag">Demo event</span>
          <small>{event.time}</small>
        </div>
        <p className="explain">{event.detail}</p>
        {strategy && (
          <button className="secondary" onClick={() => go("strategy/" + strategy.id)}>
            <Coin asset={strategy.symbol} size={22} />
            {strategy.name}
            <ChevronRight />
          </button>
        )}
      </div>
    </Sheet>
  );
}
