import { useText, useTime } from "./language";
import { useOps } from "./operations";
import { itemName } from "../lib/operations";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowRight, Check, ChevronRight, CirclePause, Search, X } from "lucide-react";
import {
  assets,
  label,
  makeRule,
  money,
  symbols,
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
  const tr = useText();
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
      aria-label={tr(title)}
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
          <h2>{tr(title)}</h2>
          <button className="icon-btn" aria-label={tr("Close")} onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function Conditions({ rule, set }: { rule: Rule; set: (next: Rule) => void }) {
  const tr = useText();
  return (
    <>
      <label>
        {tr("Asset")}{" "}
        <select
          value={rule.symbol}
          onChange={(e) => {
            const symbol = e.target.value as Asset;
            set({ ...rule, symbol, name: rule.name.replace(rule.symbol, symbol) });
          }}
        >
          {symbols.map((s) => (
            <option key={s} value={s}>
              {assets[s].name} · {s}
            </option>
          ))}
        </select>
      </label>
      <div className="two-fields">
        <label>
          {tr("From day open")}{" "}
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
            <option value="drops">{tr("Drops by at least")}</option>
            <option value="rises">{tr("Rises by at least")}</option>
          </select>
        </label>
        <label>
          {tr("Change (%)")}{" "}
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
  const tr = useText();
  const [rule, set] = useState(initial);
  return (
    <Sheet title={tr("New price alert")} close={close}>
      <form
        className="sheet-body stack"
        onSubmit={(e) => {
          e.preventDefault();
          save(rule);
        }}
      >
        <Conditions rule={rule} set={set} />
        <div className="hint">
          {tr(
            "Track this condition independently against the demo snapshot. No orders or external notifications.",
          )}
        </div>
        <button className="primary stretch">
          {tr("Track signal")} <ArrowRight />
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
  const tr = useText();
  return (
    <Sheet
      title={strategy.active ? tr("Pause new entries?") : tr("Resume simulation?")}
      close={close}
      center
    >
      <div className="sheet-body stack">
        <div className="entity">
          <Coin asset={strategy.symbol} />
          <strong>
            {strategy.name} · v{strategy.version}
          </strong>
        </div>
        <p>
          {strategy.active
            ? tr("Existing positions and history stay visible. No new simulated entries while paused.")
            : tr("Resume the saved rule in this workspace. No exchange orders will be placed.")}
        </p>
        <div className="hint">
          {tr(label(strategy))} {tr("· Buy")} {money(strategy.amount)} {tr("at most once a day")}
        </div>
        <div className="actions">
          <button className="secondary" onClick={close}>
            {tr("Cancel")}
          </button>
          <button className="primary" onClick={apply}>
            {strategy.active ? <CirclePause /> : <Check />}
            {strategy.active ? tr("Pause entries") : tr("Resume simulation")}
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
  const tr = useText(),
    { items } = useOps();
  const [q, set] = useState("");
  // Server records first: they are the account's real tasks, alerts and tracked strategies.
  const results = [
    ...items
      .filter((x) => x.state !== "draft")
      .map((x) => [
        itemName(x) + tr(" · Server", " · 服务端"),
        x.kind === "strategy" ? "Strategy" : "Signal",
        "server/" + x.kind + "/" + x.id,
      ]),
    ...data.strategies.map((s) => [s.name, "Strategy", "strategy/" + s.id]),
    ...data.jobs.map((j) => [j.title, "Signal", "job/" + j.id]),
    ...data.trials.map((t) => [trialTitle(t), "Experiment", "experiment/" + t.id]),
    ...data.signals.map((s) => [label(s), "Signal", "job/" + s.id]),
    ...data.notes.map((n) => [
      [n.title, n.text, n.url].filter(Boolean).join(" · "),
      "Note",
      "notebook/" + n.id,
    ]),
    ...data.events.map((e) => [e.title, "Activity", "activity"]),
  ].filter(([text, type]) =>
    (text + " " + type + " " + tr(type) + " " + tr(text)).toLowerCase().includes(q.toLowerCase().trim()),
  );
  return (
    <Sheet title={tr("Search workspace")} close={close} center>
      <div className="sheet-body stack">
        <div className="search-field">
          <Search />
          <input
            autoFocus
            aria-label={tr("Search workspace")}
            placeholder={tr("Search strategies, signals, notes…")}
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
              <span>{type === "Activity" || type === "Signal" ? tr(text) : text}</span>
              <small>{tr(type)}</small>
              <ChevronRight />
            </button>
          ))}
          {!results.length && <p>{tr("No matches. Try a different name or asset.")}</p>}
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
  const tr = useText(),
    time = useTime();
  return (
    <Sheet title={event.title} close={close}>
      <div className="sheet-body stack">
        <div className="line">
          <span className="tag">
            {event.sample ? tr("Demo event") : tr("Local record", "本地记录")}
          </span>
          <small>{time(event.time)}</small>
        </div>
        <p className="explain">{tr(event.detail)}</p>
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
