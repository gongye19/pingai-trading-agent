import { useText } from "./language";
import { useState } from "react";
import { ArrowRight, Bookmark, Check, ChevronDown, Sparkles } from "lucide-react";
import { markets, type Market, type Data, interpret, label, money } from "../lib/demo";
import { Mark } from "./art";
import { Composer } from "./overview";

export function Assistant({
  market,
  data,
  query,
  strategyId,
  ask,
  note,
  explore,
  signal,
}: {
  market: Market;
  data: Data;
  query: string;
  strategyId?: string;
  ask: (q: string) => void;
  note: (q: string) => void;
  explore: (q: string) => void;
  signal: (q: string) => void;
}) {
  const tr = useText();
  const prompts = [
    "If " + markets[market].initial + " drops 3% today, buy $100 of it.",
    "Why didn’t " + markets[market].highlight + " buy again?",
    "I’m nervous about the market this month.",
  ];
  const parsed = interpret(query);
  const { asset, rule } = parsed;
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
  const answer =
    strategyId && item
      ? (data.events.find((e) => e.strategy === item.id)?.detail ??
        tr("No activity for this strategy yet."))
      : rule
        ? tr(
            "What is the reference price, and how long should we test the idea? I can help clarify these in Experiments.",
          )
        : why
          ? (data.events.find((e) => e.strategy === item.id && e.kind === "signal")?.detail ??
            data.events.find((e) => e.strategy === item.id)?.detail ??
            tr("No events for this strategy yet."))
          : portfolio
            ? tr(
                `Across ${data.strategies.length} strategies, net P&L is ${money(total, true)}. ${best.name} accounts for ${money(best.pnl ?? 0, true)}. This is an illustrative portfolio snapshot.`,
                `共 ${data.strategies.length} 个策略，净盈亏为 ${money(total, true)}，其中 ${best.name} 贡献了 ${money(best.pnl ?? 0, true)}。以上为示例组合快照。`,
              )
            : tr(
                "Which outcome would count as evidence? You can explore a historical test, schedule recurring research or keep this idea as a note.",
              );
  return (
    <div className="assistant">
      {!query ? (
        <div className="welcome">
          <Mark size={48} />
          <h1>{tr("What’s your market idea?")}</h1>
          <p>{tr("Explore a thought or draft a rule for a simulated trade.")}</p>
        </div>
      ) : (
        <>
          <div className="line">
            <span className="eyebrow">{tr("Local preview")}</span>
            <button className="subtle" onClick={() => ask("")}>
              {tr("New idea")}
            </button>
          </div>
          <div className="question">{query}</div>
          <div className="reply">
            <Mark size={26} />
            <div>
              <b>PingAI</b>
              <p>{tr(answer)}</p>
              <button className="trail-toggle" aria-expanded={show} onClick={() => toggle(!show)}>
                <Check size={15} />
                {tr("2 steps completed")} <ChevronDown size={15} />
              </button>
              {show && (
                <ol className="trail">
                  <li>
                    <Check />
                    {tr("Read your idea")}{" "}
                    <small>{item?.name ?? asset ?? tr("No supported asset specified")}</small>
                  </li>
                  <li>
                    <Check />
                    {rule
                      ? tr("Prepared an editable rule")
                      : why || portfolio
                        ? tr("Checked example activity")
                        : tr("Checked for a price rule")}
                    <small>{rule ? tr(label(rule)) : tr("Local data")}</small>
                  </li>
                </ol>
              )}
              <div className="actions start">
                <button className="secondary" disabled={saved} onClick={() => note(query)}>
                  <Bookmark />
                  {saved ? tr("Saved to notebook") : tr("Save note")}
                </button>
                <button className="secondary" onClick={() => signal(query)}>
                  {tr("Create signal")}
                </button>
                <button className="primary" onClick={() => explore(query)}>
                  {tr("Start experiment")} <ArrowRight />
                </button>
              </div>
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
        placeholder={
          query ? tr("Explore another idea…") : tr("Describe an idea or a research question…")
        }
      />
      <small className="disclosure">
        <Sparkles size={14} />{" "}
        {tr("Interactive demo · Local examples, no connected AI model or orders.")}
      </small>
      {!query && (
        <div className="examples">
          {prompts.map((q) => (
            <button key={q} onClick={() => ask(tr(q))}>
              {tr(q)}
              <ArrowRight size={15} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
