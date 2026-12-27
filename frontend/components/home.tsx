import { useState } from "react";
import { ArrowRight, Sparkles, X, MessagesSquare } from "lucide-react";
import {
  assets,
  homeData,
  marketOf,
  money,
  type Asset,
  type Item,
  type Market,
  type Period,
  marketQuestion,
} from "../lib/demo";
import { serverItems, triggers } from "../lib/operations";
import type { Studio } from "../lib/studio";
import type { Scope } from "../lib/sessions";
import { useText } from "./language";
import { Landscape } from "./art";
import { Composer, Heading, Strategies } from "./overview";
import { useOps } from "./operations";
import { Watchlist } from "./watchlist";
import { SignalFeed } from "./signal-feed";

type Log = (
  title: string,
  detail: string,
  area: string,
  actor?: Item["actor"],
  values?: Partial<Studio>,
) => void;

// Home: watchlist, market updates, strategies and signals. Server records come first.
export function HomeOverview({
  data,
  selected,
  interest,
  asOf,
  log,
  showAsset,
  editWatch,
  ask,
  go,
  openServer,
  showSignal,
  readFeed,
}: {
  data: Studio;
  selected: Market[];
  interest: string;
  asOf: number;
  log: Log;
  showAsset: (a: Asset) => void;
  editWatch: () => void;
  ask: (q: string, scope: Scope) => void;
  go: (to: string) => void;
  openServer: (kind: string, ref: string) => void;
  showSignal: (ref: string) => void;
  readFeed: (key: string) => void;
}) {
  const tr = useText(),
    ops = useOps();
  const home = homeData({ ...data, strategies: data.strategies.filter((s) => !s.archived) }, selected);
  const tracked = serverItems(ops.items, "strategy").filter((x) =>
    selected.includes(marketOf(x.spec.symbol as Asset)),
  );
  const kinds: Record<string, string> = {
    alert: tr("Price alert", "价格提醒"),
    task: tr("Research task", "研究任务"),
    strategy: tr("Forward tracking", "前向跟踪"),
  };
  return (
    <>
      <div className="dashboard home-grid">
        <Watchlist
          asOf={asOf}
          choice={data.watchSymbol}
          select={(watchSymbol) =>
            log(tr("Chart changed", "已切换行情"), watchSymbol, "Watchlist", "user", { watchSymbol })
          }
          onRange={(symbol: Asset, range: Period) =>
            log(tr("Chart period changed", "已切换图表区间"), symbol + " · " + range, "Watchlist")
          }
          watch={home.watch}
          show={showAsset}
          edit={editWatch}
        />
        <MarketUpdates
          key={interest}
          selected={selected}
          show={showAsset}
          ask={(q) => ask(q, { entry: "market", markets: selected })}
          onQuestion={() =>
            log(
              tr("Market question answered", "已回复市场提问"),
              tr("Demo snapshot", "示例行情"),
              tr("Market updates", "市场资讯"),
              "ai",
            )
          }
        />
      </div>
      <div className="dashboard home-bottom">
        <section className="card">
          <Heading title={tr("Strategies")} action={() => go("strategies")} />
          <Strategies
            strategies={home.strategies.slice(0, 4)}
            go={go}
            server={tracked}
            open={(x) => openServer(x.kind, x.id)}
          />
        </section>
        <SignalFeed
          key={"feed-" + interest}
          asOf={asOf}
          jobs={home.jobs}
          signals={home.signals}
          onRead={readFeed}
          show={showSignal}
          server={triggers(ops.events)
            .slice(0, 5)
            .map((e) => ({
              key: "server-" + e.id,
              title: e.title,
              source: tr("Server", "服务端") + " · " + (kinds[e.kind] ?? e.kind),
              time: Date.parse(e.created),
              open: () => openServer(e.kind, e.ref),
            }))}
        />
      </div>
    </>
  );
}

function change(move: number) {
  return (move > 0 ? "+" : "") + move.toFixed(2) + "%";
}

const updates = {
  stocks: [
    ["NVDA", "NVIDIA rises more than 2% from the open", "英伟达较开盘价上涨逾 2%"],
    ["AAPL", "Apple trades higher as Microsoft slips", "苹果走高，微软小幅下跌"],
    ["TSLA", "Tesla leads the group with a gain above 3%", "特斯拉较开盘上涨逾 3%"],
  ],
  crypto: [
    ["BTC", "Bitcoin advances more than 2% from the daily open", "比特币较日开盘价上涨逾 2%"],
    ["ETH", "Ether moves higher while Solana retreats", "以太坊上涨，Solana 回落"],
    ["HYPE", "Hyperliquid outpaces Bitcoin and Ether", "Hyperliquid 涨幅超过比特币和以太坊"],
  ],
} as const;

export function MarketUpdates({
  selected,
  show,
  ask,
  onQuestion,
}: {
  selected: Market[];
  show: (s: Asset) => void;
  ask: (q: string) => void;
  onQuestion: () => void;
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
            {selected.flatMap((m, i) =>
              updates[m].slice(0, selected.length === 2 ? 2 - i : 3).map(([symbol, en, zh]) => (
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
          ask={(q) => {
            if (q) {
              set(q);
              onQuestion();
            } else ask("");
          }}
          placeholder={tr("Ask about these updates…", "就这些资讯提问…")}
        />
      </div>
    </section>
  );
}
