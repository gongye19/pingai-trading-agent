import { QuoteStatus } from "./quote-age";
import { Landscape } from "../shared/art";
import { Sparkles } from "lucide-react";
import { entryLabel, movers, percent, quoteProvider, testnet, type Chart } from "../../lib/api/market";
import { useText } from "../shared/language";
import { Composer } from "./overview";
import type { useCharts } from "./use-market";

// What each move is measured against. Public and Testnet rows can sit side by side.
function basis(c: Chart, tr: ReturnType<typeof useText>) {
  if (testnet(c.symbol) || c.venue === "hyperliquid-testnet") return tr("over 24 hours", "24 小时内");
  return c.previousClose
    ? tr("since previous close", "较前收盘")
    : tr("in the latest session", "最近交易时段");
}

const market = {
  stocks: ["US Stocks", "美股"],
  crypto: ["Digital Assets", "虚拟资产"],
  perp: ["Perp", "永续"],
  spot: ["Spot", "现货"],
} as const;

// The largest 1D moves on the person's watchlist, each with its own source and basis.
export function MarketUpdates({
  daily,
  symbols,
  initializing,
  select,
  ask,
}: {
  daily: ReturnType<typeof useCharts>;
  symbols: string[];
  initializing: boolean;
  select: (symbol: string) => void;
  ask: (question: string) => void;
}) {
  const tr = useText();
  const { data, loading: reading, retry } = daily;
  const loading = reading || initializing;
  const charts = Object.values(data).flatMap((s) => (s.chart ? [s.chart] : []));
  const failed = Object.values(data).some((s) => s.error === "unavailable");
  const top = movers(charts);
  return (
    <section className="card brief market-feed contra-feed">
      <div className="brief-art">
        <Landscape />
        <h2>
          <Sparkles size={18} />
          {tr("Market updates", "市场资讯")}
        </h2>
      </div>
      <div className="brief-content">
        <div className="headlines">
          {top.map((c) => {
            const up = c.changePct >= 0;
            const move = Math.abs(c.changePct).toFixed(2) + "%";
            const since = basis(c, tr);
            const kind: readonly [string, string] = market[c.market] ?? market.crypto;
            const source = quoteProvider(c.symbol, c) ?? tr("Public", "公开行情");
            return (
              <button key={c.symbol} onClick={() => select(c.symbol)}>
                <small>
                  <span>{tr(...kind)}</span> <span>·</span> <span>{source}</span> <span>·</span>{" "}
                  <span>{entryLabel(c.symbol)}</span> <span>·</span>{" "}
                  <time dateTime={c.asOf} title={new Date(c.asOf).toLocaleString()}>
                    {new Date(c.asOf).toLocaleDateString(tr("en-US", "zh-CN"), {
                      month: "short",
                      day: "numeric",
                    })}
                  </time>{" "}
                  <span className={up ? "pos" : "neg"}>{percent(c.changePct)}</span>
                  <QuoteStatus chart={c} inButton />
                </small>
                <b>
                  {c.changePct === 0
                    ? tr(`${c.name} unchanged ${since}`, `${c.name} ${since}持平`)
                    : tr(
                        `${c.name} ${up ? "rises" : "falls"} ${move} ${since}`,
                        `${c.name} ${since}${up ? "上涨" : "下跌"} ${move}`,
                      )}
                </b>
              </button>
            );
          })}
          {!!top.length && failed && (
            <div className="quote-partial">
              {tr("Some prices unavailable", "部分行情暂不可用")}{" "}
              <button className="subtle" onClick={() => retry()}>{tr("Retry", "重试")}</button>
            </div>
          )}
          {!top.length && (
            <p className="empty" role={loading ? "status" : undefined}>
              {!symbols.length && !initializing
                ? tr(
                    "Add assets to your watchlist to see their moves.",
                    "添加自选后，这里会显示涨跌。",
                  )
                : loading
                  ? tr("Loading prices…", "正在加载行情…")
                  : tr("Market data unavailable", "行情暂不可用")}{" "}
              {!loading && failed && (
                <button className="subtle" onClick={() => retry()}>
                  {tr("Retry", "重试")}
                </button>
              )}
            </p>
          )}
        </div>
        <Composer ask={ask} placeholder={tr("Ask about these updates…", "就这些资讯提问…")} />
      </div>
    </section>
  );
}
