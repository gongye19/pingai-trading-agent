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
  Sparkles,
} from "lucide-react";
import {
  markets,
  assets,
  type Asset,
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
          <button key={e.id} onClick={() => select(e)} className="event">
            <span className={"event-icon " + e.kind}>
              <Icon size={17} />
            </span>
            <span>
              <b>{tr(e.title)}</b>
              <small>
                {data.strategies.find((s) => s.id === e.strategy)?.name ??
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

export function Brief({
  market,
  data,
  ask,
  open,
}: {
  market: Market;
  data: Pick<Data, "signals" | "strategies"> & { jobs?: { active: boolean }[] };
  ask: (q: string) => void;
  open: () => void;
}) {
  const tr = useText();
  const active = data.strategies.filter((s) => s.active).length;
  const best = data.strategies.reduce((a, b) => ((a.pnl ?? 0) > (b.pnl ?? 0) ? a : b));
  return (
    <section className="card brief">
      <div className="brief-art">
        <Landscape />
        <h2>
          <Sparkles size={18} /> {tr("Daily brief")}
        </h2>
      </div>
      <div className="brief-content">
        <p>
          <b>{best.name}</b> {tr("leads your portfolio with")}{" "}
          <strong className="pos">{money(best.pnl ?? 0, true)}</strong>
          {tr(" in net gains.", "。")}
        </p>
        <p>
          {active} {tr("of")} {data.strategies.length} {tr("strategies are running.")}{" "}
          {data.signals.filter((s) => s.active).length +
            (data.jobs?.filter((j) => j.active).length ?? 0)}{" "}
          {tr("signals tracked.")}
        </p>
        <p>
          {markets[market].highlight}{" "}
          {tr("hit its daily buy limit, so the latest signal didn’t open a new position.")}
        </p>
        <button className="brief-link" onClick={open}>
          {tr("Read full brief")} <ArrowRight size={15} />
        </button>
        <Composer ask={ask} placeholder={tr("Ask about your portfolio…")} />
      </div>
    </section>
  );
}

const updates = {
  stocks: [
    ["NVDA", "NVIDIA rises more than 2% from the open", "英伟达较开盘价上涨逾 2%"],
    ["AAPL", "Apple trades higher as Microsoft slips", "苹果走高，微软小幅下跌"],
  ],
  crypto: [
    ["BTC", "Bitcoin advances more than 2% from the daily open", "比特币较日开盘价上涨逾 2%"],
    ["ETH", "Ether moves higher while Solana retreats", "以太坊上涨，Solana 回落"],
  ],
} as const;

export function MarketDigest({ selected, show }: { selected: Market[]; show: (s: Asset) => void }) {
  const tr = useText();
  return (
    <section className="market-digest card">
      <div className="line">
        <h2>{tr("Market updates", "市场资讯")}</h2>
        <small>{tr("Sample snapshot", "示例行情")}</small>
      </div>
      <div className="digest-items">
        {selected.flatMap((m) =>
          updates[m].slice(0, selected.length === 2 ? 1 : 2).map(([symbol, en, zh]) => (
            <button key={symbol} onClick={() => show(symbol)}>
              <Coin asset={symbol} size={34} />
              <span>
                <b>{tr(en, zh)}</b>
                <small>
                  {m === "stocks" ? tr("US Stocks", "美股") : tr("Digital Assets", "虚拟资产")} ·{" "}
                  {symbol} <span className="pos">+{assets[symbol].move.toFixed(2)}%</span>
                </small>
              </span>
              <ChevronRight size={16} />
            </button>
          )),
        )}
      </div>
    </section>
  );
}
