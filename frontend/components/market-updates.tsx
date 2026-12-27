import { Landscape } from "./art";
import { Sparkles } from "lucide-react";
import { movers, percent } from "../lib/market";
import { useText } from "./language";
import { Composer } from "./overview";
import { useCharts } from "./use-market";

// The largest moves on the person's watchlist since the previous close, from Yahoo Finance.
export function MarketUpdates({
  symbols,
  initializing,
  select,
  ask,
}: {
  symbols: string[];
  initializing: boolean;
  select: (symbol: string) => void;
  ask: (question: string) => void;
}) {
  const tr = useText();
  const { data, loading: reading, retry } = useCharts(symbols, "1D");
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
            return (
              <button key={c.symbol} onClick={() => select(c.symbol)}>
                <small>
                  {c.market === "stocks"
                    ? tr("US Stocks", "美股")
                    : tr("Digital Assets", "虚拟资产")}{" "}
                  <span>·</span> {c.symbol} <span>·</span>{" "}
                  <time dateTime={c.asOf} title={new Date(c.asOf).toLocaleString()}>
                    {new Date(c.asOf).toLocaleDateString(tr("en-US", "zh-CN"), {
                      month: "short",
                      day: "numeric",
                    })}
                  </time>{" "}
                  <span className={up ? "pos" : "neg"}>{percent(c.changePct)}</span>
                </small>
                <b>
                  {c.changePct === 0
                    ? tr(c.name + " unchanged", c.name + " 持平")
                    : tr(
                        `${c.name} ${up ? "rises" : "falls"} ${move}`,
                        `${c.name} ${up ? "上涨" : "下跌"} ${move}`,
                      )}
                </b>
              </button>
            );
          })}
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
                <button className="subtle" onClick={retry}>
                  {tr("Retry", "重试")}
                </button>
              )}
            </p>
          )}
          {top.length > 0 && (
            <small className="quote-source">
              {top[0].source} ·{" "}
              {top.every((c) => c.previousClose)
                ? tr("since previous close", "较前收盘")
                : tr("latest session", "最近交易时段")}
            </small>
          )}
        </div>
        <Composer ask={ask} placeholder={tr("Ask about these updates…", "就这些资讯提问…")} />
      </div>
    </section>
  );
}
