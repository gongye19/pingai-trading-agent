import { useState } from "react";
import { ArrowRight, Bookmark, Check, ChevronDown, Sparkles } from "lucide-react";
import {
  markets,
  marketOf,
  type Market,
  type Data,
  type Asset,
  type Rule,
  interpret,
  label,
  money,
} from "../lib/demo";
import { Mark } from "./art";
import { Composer } from "./overview";
import { Replay } from "./performance";

export function Assistant({
  market,
  moveIdea,
  data,
  query,
  strategyId,
  ask,
  note,
  draft,
  signal,
  asOf,
}: {
  market: Market;
  moveIdea: (market: Market, text: string) => void;
  data: Data;
  query: string;
  strategyId?: string;
  ask: (q: string) => void;
  note: (q: string) => void;
  draft: (r: Rule) => void;
  signal: (a: Asset, rule?: Rule) => void;
  asOf: number;
}) {
  const prompts = [
    "If " + markets[market].initial + " drops 3% today, buy $100 of it.",
    "Why didn’t " + markets[market].highlight + " buy again?",
    "I’m nervous about the market this month.",
  ];
  const parsed = interpret(query);
  const other = parsed.asset && marketOf(parsed.asset) !== market ? marketOf(parsed.asset) : undefined;
  const { asset, rule } = other ? { asset: undefined, rule: null } : parsed;
  const best = data.strategies.reduce((a, b) => ((a.pnl ?? 0) > (b.pnl ?? 0) ? a : b));
  const [show, toggle] = useState(false);
  const saved = data.notes.some((n) => n.text === query);
  const item = strategyId
    ? data.strategies.find((s) => s.id === strategyId)
    : asset
      ? (data.strategies.find((s) => s.id === asset.toLowerCase() && s.symbol === asset) ??
        data.strategies.find((s) => s.symbol === asset))
      : undefined;
  const why = item && /why|为何|为什么/i.test(query);
  const portfolio = /portfolio|brief|盈亏|组合/i.test(query);
  const total = data.strategies.reduce((t, s) => t + (s.pnl ?? 0), 0);
  const answer = other
    ? parsed.asset +
      " belongs in " +
      markets[other].title +
      ". Continue there to keep your strategies and results separate."
    : strategyId && item
      ? (data.events.find((e) => e.strategy === item.id)?.detail ?? "No activity for this strategy yet.")
      : rule
        ? "I found a possible entry rule. Review the assumptions before starting a simulation."
        : why
          ? (data.events.find((e) => e.strategy === item.id && e.kind === "signal")?.detail ??
            data.events.find((e) => e.strategy === item.id)?.detail ??
            "No events for this strategy yet.")
          : portfolio
            ? "Across " +
              data.strategies.length +
              " strategies, net P&L is " +
              money(total, true) +
              ". " +
              best.name +
              " accounts for " +
              money(best.pnl ?? 0, true) +
              ". This is an illustrative portfolio snapshot."
            : "What would you like to track, and over what period? Keep this as a research note, or specify a supported asset, a move from the day open, and a buy amount.";
  return (
    <div className="assistant">
      {!query ? (
        <div className="welcome">
          <Mark size={48} />
          <h1>What’s your market idea?</h1>
          <p>Explore a thought or draft a rule for a simulated trade.</p>
        </div>
      ) : (
        <>
          <div className="line">
            <span className="eyebrow">Local preview</span>
            <button className="subtle" onClick={() => ask("")}>
              New idea
            </button>
          </div>
          <div className="question">{query}</div>
          <div className="reply">
            <Mark size={26} />
            <div>
              <b>PingAI</b>
              <p>{answer}</p>
              {other ? (
                <button className="primary" onClick={() => moveIdea(other, query)}>
                  Open in {markets[other].title} <ArrowRight />
                </button>
              ) : (
                <>
                  <button className="trail-toggle" aria-expanded={show} onClick={() => toggle(!show)}>
                    <Check size={15} />
                    {rule ? "3 steps completed" : "2 steps completed"}
                    <ChevronDown size={15} />
                  </button>
                  {show && (
                    <ol className="trail">
                      <li>
                        <Check />
                        Read your idea{" "}
                        <small>{item?.name ?? asset ?? "No supported asset specified"}</small>
                      </li>
                      <li>
                        <Check />
                        {rule
                          ? "Prepared an editable rule"
                          : why || portfolio
                            ? "Checked example activity"
                            : "Checked for a price rule"}
                        <small>{rule ? label(rule) : "Local data"}</small>
                      </li>
                      {rule && (
                        <li>
                          <Check />
                          Calculated a 30-day illustration <small>Synthetic prices</small>
                        </li>
                      )}
                    </ol>
                  )}
                  {rule && (
                    <div className="card idea">
                      <h2>{rule.name}</h2>
                      <p>
                        If {label(rule)} from the day open, buy {money(rule.amount)} at most once per
                        day. {rule.today ? "Today only." : "Proposed duration: 30 days."}
                      </p>
                      <Replay rule={rule} asOf={asOf} />
                      <button className="primary stretch" onClick={() => draft(rule)}>
                        Review strategy <ArrowRight />
                      </button>
                    </div>
                  )}
                  <div className="actions start">
                    <button className="secondary" disabled={saved} onClick={() => note(query)}>
                      <Bookmark />
                      {saved ? "Saved to notebook" : "Save note"}
                    </button>
                    {asset && (
                      <button className="secondary" onClick={() => signal(asset, rule ?? undefined)}>
                        Create signal
                      </button>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        </>
      )}
      <Composer
        large
        ask={(q) => {
          toggle(false);
          ask(q);
        }}
        placeholder={query ? "Explore another idea…" : "Describe an idea or a price-based entry rule…"}
      />
      <small className="disclosure">
        <Sparkles size={14} /> Interactive demo · Local examples, no connected AI model or orders.
      </small>
      {!query && (
        <div className="examples">
          {prompts.map((q) => (
            <button key={q} onClick={() => ask(q)}>
              {q}
              <ArrowRight size={15} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
