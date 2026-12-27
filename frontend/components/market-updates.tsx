import { useId } from "react";
import { Sparkles } from "lucide-react";
import { movers, percent } from "../lib/market";
import { useText } from "./language";
import { Composer } from "./overview";
import { useCharts } from "./use-market";

// The largest moves on the person's watchlist since the previous close, from Yahoo Finance.
export function MarketUpdates({
  symbols,
  select,
  ask,
}: {
  symbols: string[];
  select: (symbol: string) => void;
  ask: (question: string) => void;
}) {
  const tr = useText();
  const { data, loading, retry } = useCharts(symbols, "1D");
  const charts = Object.values(data).flatMap((s) => (s.chart ? [s.chart] : []));
  const failed = Object.values(data).some((s) => s.error === "unavailable");
  const top = movers(charts);
  return (
    <section className="card brief market-feed contra-feed">
      <div className="brief-art">
        <ContraLandscape />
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
                  {c.market === "stocks" ? tr("US Stocks", "美股") : tr("Digital Assets", "虚拟资产")}{" "}
                  <span>·</span> {c.symbol}{" "}
                  <span className={up ? "pos" : "neg"}>{percent(c.changePct)}</span>
                </small>
                <b>
                  {tr(
                    `${c.name} ${up ? "rises" : "falls"} ${move}`,
                    `${c.name} ${up ? "上涨" : "下跌"} ${move}`,
                  )}
                </b>
              </button>
            );
          })}
          {!top.length && (
            <p className="empty" role={loading ? "status" : undefined}>
              {!symbols.length
                ? tr("Add assets to your watchlist to see their moves.", "添加自选后，这里会显示涨跌。")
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

// The Overview landscape in Contra blue.
function ContraLandscape() {
  const id = useId().replaceAll(":", "");
  const mountains = [
    [69, 72, 75, 71, 67, 62, 64, 61, 54, 51, 53, 45, 40, 43, 39, 35, 30, 34, 29, 27, 24],
    [88, 85, 82, 75, 71, 73, 66, 67, 64, 59, 57, 59, 56, 53, 51, 52, 44, 42, 38, 36, 32],
    [58, 54, 58, 62, 65, 66, 72, 76, 74, 78, 80, 78, 73, 75, 71, 65, 63, 60, 54, 52, 48],
    [72, 70, 75, 77, 82, 84, 86, 91, 89, 90, 84, 79, 82, 78, 80, 77, 72, 67, 59, 58, 54],
    [89, 86, 92, 94, 92, 96, 98, 101, 102, 95, 96, 91, 89, 87, 88, 85, 81, 78, 72, 71, 69],
  ];
  return (
    <svg className="landscape" viewBox="0 0 360 119" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id={id + "sky"} x2=".7" y2="1">
          <stop stopColor="#f8faff" />
          <stop offset="1" stopColor="#d9e4fb" />
        </linearGradient>
        <linearGradient id={id + "veil"} x2="0" y2="1">
          <stop stopColor="#fff" stopOpacity="0" offset=".5" />
          <stop stopColor="#fff" offset=".97" />
        </linearGradient>
        <filter id={id + "grain"}>
          <feTurbulence type="fractalNoise" baseFrequency=".68" numOctaves="3" stitchTiles="stitch" />
        </filter>
      </defs>
      <path fill={`url(#${id}sky)`} d="M0 0H360V119H0Z" />
      <circle cx="268" cy="43" r="21" fill="#5b7fd0" />
      {mountains.map((heights, k) => {
        const path = Array.from({ length: 361 }, (_, i) => {
          const t = i / 18,
            j = Math.min(19, Math.floor(t));
          const height = heights[j] + (heights[j + 1] - heights[j]) * (t - j);
          const grain =
            Math.sin(i * 77 + k * 717) * 0.55 +
            Math.cos(i * 0.65 + k) * 0.6 +
            Math.sin(i * 0.29 + k) * 1.3 +
            Math.sin(i * 2.5) * 0.42;
          return (i ? "L" : "M") + i + " " + (height + grain).toFixed(1);
        }).join("");
        return (
          <path
            key={k}
            d={path + "L360 120H0Z"}
            fill={["#d3defa", "#b6c9f2", "#98b2ea", "#6e8fdb", "#335fbb"][k]}
          />
        );
      })}
      <path
        d="M0 0H360V119H0Z"
        filter={`url(#${id}grain)`}
        opacity=".16"
        style={{ mixBlendMode: "multiply" }}
      />
      <g stroke="#2a4d97" strokeWidth=".95" fill="none" strokeLinecap="round">
        <path d="M194 33q3-1 5 2 1-3 5-4M211 24q2-.4 3.6 1.6 1.5-2.5 4-2.5M220 36q2-1 3.5 1 1-2 3-2" />
      </g>
      <path fill={`url(#${id}veil)`} d="M-1 0H361V121H-1Z" />
    </svg>
  );
}
