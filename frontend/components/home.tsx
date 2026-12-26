import { useState } from "react";
import { ArrowRight, Newspaper, Sparkles, X, MessagesSquare } from "lucide-react";
import { assets, money, type Asset, type Market, type Strategy, marketQuestion } from "../lib/demo";
import { useText } from "./language";
import { Landscape } from "./art";
import { Composer } from "./overview";

function change(move: number) {
  return (move > 0 ? "+" : "") + move.toFixed(2) + "%";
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

export function MarketUpdates({
  selected,
  show,
  ask,
}: {
  selected: Market[];
  show: (s: Asset) => void;
  ask: (q: string) => void;
}) {
  const tr = useText();
  const [question, set] = useState("");
  const result = marketQuestion(question, selected);
  return (
    <section className="card brief market-feed">
      <div className="brief-art">
        <Landscape />
        <h2>
          <Sparkles size={18} />
          {tr("Market updates", "市场资讯")}
        </h2>
      </div>
      <div className="brief-content">
        {!question ? (
          <div className="headlines">
            {selected.flatMap((m) =>
              updates[m].slice(0, selected.length === 2 ? 1 : 2).map(([symbol, en, zh]) => (
                <button key={symbol} onClick={() => show(symbol)}>
                  <small>
                    {m === "stocks" ? tr("US Stocks", "美股") : tr("Digital Assets", "虚拟资产")}{" "}
                    <span>·</span> {symbol} <span className="pos">{change(assets[symbol].move)}</span>
                  </small>
                  <b>{tr(en, zh)}</b>
                </button>
              )),
            )}
          </div>
        ) : (
          <div className="market-answer" aria-live="polite">
            <div className="line">
              <b>{question}</b>
              <button
                className="icon-btn"
                aria-label={tr("Back to updates", "返回资讯")}
                onClick={() => set("")}
              >
                <X size={16} />
              </button>
            </div>
            {result.length > 0 ? (
              <>
                <small>{tr("Demo snapshot · Change since open", "示例快照 · 较开盘涨跌")}</small>
                {result.map((symbol) => (
                  <button className="line" key={symbol} onClick={() => show(symbol)}>
                    <b>{symbol}</b>
                    <span>{money(assets[symbol].price)}</span>
                    <strong className={assets[symbol].move < 0 ? "neg" : "pos"}>
                      {change(assets[symbol].move)}
                    </strong>
                  </button>
                ))}
                {/why|为什么|原因|为何/i.test(question) && (
                  <p>
                    {tr(
                      "Prices alone don’t explain this move. No news source is connected.",
                      "仅凭价格无法解释原因，当前未连接新闻源。",
                    )}
                  </p>
                )}
              </>
            ) : (
              <p>
                {tr(
                  "I can compare sample prices and daily movers. Try “Which asset rose most?”",
                  "当前可对比示例价格和日内涨跌。试试问“哪个标的涨幅最大？”",
                )}
              </p>
            )}
            <button className="subtle" onClick={() => ask(question)}>
              <MessagesSquare size={15} />
              {tr("Open in AI Workspace", "在 AI 工作区继续")}
              <ArrowRight size={14} />
            </button>
          </div>
        )}
        <Composer
          ask={(q) => (q ? set(q) : ask(""))}
          placeholder={tr("Ask about these updates…", "就这些资讯提问…")}
        />
      </div>
    </section>
  );
}

export function DailyBrief({
  strategies,
  date,
  open,
}: {
  strategies: Strategy[];
  date: string;
  open: () => void;
}) {
  const tr = useText();
  const active = strategies.filter((s) => s.active).length;
  const best = strategies.reduce((a, b) => ((a.pnl ?? 0) > (b.pnl ?? 0) ? a : b));
  return (
    <button className="card daily-strip" onClick={open}>
      <span className="daily-icon">
        <Newspaper size={21} />
      </span>
      <span className="daily-copy">
        <span>
          <b>{tr("Daily brief")}</b>
          <small>{date}</small>
        </span>
        <span>
          {tr(
            `${active} of ${strategies.length} strategies are running. `,
            `共 ${strategies.length} 个策略，${active} 个运行中。`,
          )}
          {best.name}
          {tr(" leads with ", " 贡献最高，模拟净收益为 ")}
          <strong className={(best.pnl ?? 0) < 0 ? "neg" : "pos"}>{money(best.pnl ?? 0, true)}</strong>
          {tr(" in simulated gains.", "。")}
        </span>
      </span>
      <span className="subtle">
        {tr("Read full brief")} <ArrowRight size={15} />
      </span>
    </button>
  );
}
