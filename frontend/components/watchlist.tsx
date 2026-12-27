import { useState } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  Plus,
  SlidersHorizontal,
  X,
} from "lucide-react";
import {
  chartRanges,
  marketChart,
  percent,
  stamps,
  ticker,
  toggleWatch,
  usd,
  WATCH_LIMIT,
  type ChartRange,
} from "../lib/market";
import { Coin } from "./art";
import { useText } from "./language";
import { Sheet } from "./panels";
import { Plot } from "./performance";
import { failure, useCharts, type ChartState } from "./use-market";

const since: Record<ChartRange, [string, string]> = {
  "1D": ["since previous close", "较前收盘"],
  "7D": ["past 7 days", "过去 7 天"],
  "30D": ["past 30 days", "过去 30 天"],
  "90D": ["past 90 days", "过去 90 天"],
  "5Y": ["past 5 years", "过去 5 年"],
};

export function chartProblem(state: ChartState | undefined, tr: ReturnType<typeof useText>) {
  return state?.error === "unsupported"
    ? tr("Ticker not supported", "不支持该代码")
    : state?.error === "empty"
      ? tr("No prices for this period", "该时段暂无价格")
      : tr("Market data unavailable", "行情暂不可用");
}

// The person's own tickers with Yahoo Finance prices. Nothing is shown without data.
export function Watchlist({
  symbols,
  initializing,
  choice,
  select,
  save,
  ask,
}: {
  symbols: string[];
  initializing: boolean;
  choice?: string;
  select: (symbol: string) => void;
  save: (symbols: string[]) => void;
  ask: (question: string) => void;
}) {
  const tr = useText();
  const [range, setRange] = useState<ChartRange>("1D");
  const [editing, edit] = useState(false);
  const symbol = choice && symbols.includes(choice) ? choice : symbols[0];
  const { data, loading, retry } = useCharts(symbol ? [symbol] : [], range);
  const state = symbol ? data[symbol] : undefined;
  const chart = state?.chart;
  const editor = editing && (
    <WatchEditor symbols={symbols} save={save} close={() => edit(false)} />
  );
  if (initializing)
    return (
      <section className="card performance quotes" aria-busy="true">
        <h2>{tr("Watchlist")}</h2>
        <p className="empty" role="status">{tr("Loading prices…", "正在加载行情…")}</p>
      </section>
    );
  if (!symbol)
    return (
      <section className="card performance quotes">
        <h2>{tr("Watchlist")}</h2>
        <div className="empty stack">
          <p>{tr("Follow assets to see their prices here.", "添加想关注的标的，在这里查看行情。")}</p>
          <button className="secondary" data-edit-watch onClick={() => edit(true)}>
            <Plus />
            {tr("Add an asset")}
          </button>
        </div>
        {editor}
      </section>
    );
  const change = chart ? Number(chart.change) : 0;
  const Icon = change < 0 ? ArrowDownRight : ArrowUpRight;
  return (
    <section className="card performance quotes">
      <div className="line quote-head">
        <div className="quote-choice">
          <h2>{tr("Watchlist")}</h2>
          <span className="divider" />
          <label className="symbol-picker">
            <Coin asset={symbol} size={24} />
            <b>{symbol}</b>
            <ChevronDown size={15} />
            <select
              aria-label={tr("Select asset", "选择标的")}
              value={symbol}
              onChange={(e) => select(e.target.value)}
            >
              {symbols.map((s) => (
                <option value={s} key={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button
          className="icon-btn"
          aria-label={tr("Edit watchlist")}
          title={tr("Edit watchlist")}
          data-edit-watch
          onClick={() => edit(true)}
        >
          <SlidersHorizontal />
        </button>
      </div>
      <div className="chart-top">
        <div>
          {chart ? (
            <>
              <button
                className="figure"
                onClick={() =>
                  ask(tr(`How is ${symbol} trading today?`, `${symbol} 今天的走势如何？`))
                }
                aria-label={tr("Ask PingAI about " + symbol, "询问 PingAI：" + symbol)}
              >
                {usd(chart.price)} <ChevronRight size={18} />
              </button>
              <div className="change">
                <span className={change < 0 ? "neg" : "pos"}>
                  <Icon size={16} />
                  {usd(chart.change, true)} ({percent(chart.changePct)})
                </span>
                {chart.range === "1D" && !chart.previousClose
                  ? tr("today", "今日")
                  : tr(...since[chart.range])}
              </div>
            </>
          ) : (
            <span className="figure muted">—</span>
          )}
        </div>
        <div className="quote-range">
          <div className="seg" role="group" aria-label={tr("Chart period")}>
            {chartRanges.map((r) => (
              <button key={r} data-range={r} aria-pressed={range === r} onClick={() => setRange(r)}>
                {r}
              </button>
            ))}
          </div>
          {chart && (
            <small className="quote-source">
              {chart.source} · {chart.interval} ·{" "}
              <time dateTime={chart.asOf}>
                {new Date(chart.asOf).toLocaleString(tr("en-US", "zh-CN"), {
                  dateStyle: "short",
                  timeStyle: "short",
                })}
              </time>
            </small>
          )}
        </div>
      </div>
      {chart && chart.points.length > 1 ? (
        <Plot
          key={symbol + range + chart.asOf}
          chartLabel={tr(symbol + " price history", symbol + " 历史价格")}
          points={chart.points.map((p) => Number(p.price))}
          dates={stamps(chart, tr("en-US", "zh-CN"))}
          period="1D"
          asOf={Date.parse(chart.asOf)}
        />
      ) : (
        <div className="plot quote-state" role={loading ? "status" : "alert"}>
          {loading ? (
            <p>{tr("Loading prices…", "正在加载行情…")}</p>
          ) : (
            <p>
              {chart ? tr("Not enough prices to draw", "价格点不足") : chartProblem(state, tr)}{" "}
              {state?.error === "unavailable" && (
                <button className="subtle" onClick={retry}>
                  {tr("Retry", "重试")}
                </button>
              )}
            </p>
          )}
        </div>
      )}
      <div className="totals">
        <div>
          {tr("Open", "区间开盘")}
          <strong>{chart ? usd(chart.open) : "—"}</strong>
        </div>
        <div>
          {tr("High", "区间最高")}
          <strong>{chart ? usd(chart.high) : "—"}</strong>
        </div>
        <div>
          {tr("Low", "区间最低")}
          <strong>{chart ? usd(chart.low) : "—"}</strong>
        </div>
      </div>
      {editor}
    </section>
  );
}

function WatchEditor({
  symbols,
  save,
  close,
}: {
  symbols: string[];
  save: (symbols: string[]) => void;
  close: () => void;
}) {
  const tr = useText();
  const [value, set] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const full = symbols.length >= WATCH_LIMIT;
  async function add() {
    const symbol = ticker(value);
    if (!symbol) return setError(tr("Enter a ticker such as NVDA or BTC.", "请输入代码，例如 NVDA 或 BTC。"));
    if (symbols.includes(symbol)) return setError(tr("Already on your watchlist.", "已在自选中。"));
    setBusy(true);
    setError("");
    try {
      // Only tickers the source can price are saved.
      await marketChart(symbol, "1D");
      save(toggleWatch(symbols, symbol));
      set("");
    } catch (e) {
      const error = failure(e);
      setError(
        error === "empty"
          ? tr(`Yahoo Finance has no prices for ${symbol}.`, `Yahoo Finance 没有 ${symbol} 的价格。`)
          : chartProblem({ error }, tr),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet title={tr("Edit watchlist")} close={close}>
      <div className="sheet-body stack watch-editor">
        <form
          className="line"
          onSubmit={(e) => {
            e.preventDefault();
            void add();
          }}
        >
          <input
            aria-label={tr("Ticker", "代码")}
            placeholder="NVDA, BTC, ^NDX"
            value={value}
            maxLength={16}
            disabled={busy || full}
            onChange={(e) => set(e.target.value)}
          />
          <button className="secondary" disabled={busy || full || !value.trim()}>
            <Plus size={15} />
            {busy ? tr("Checking…", "正在核对…") : tr("Add", "添加")}
          </button>
        </form>
        {error && <small role="alert">{error}</small>}
        {full && <small>{tr(`Up to ${WATCH_LIMIT} tickers.`, `最多 ${WATCH_LIMIT} 个代码。`)}</small>}
        <ul className="watch-symbols">
          {symbols.map((s) => (
            <li key={s}>
              <Coin asset={s} size={24} />
              <b>{s}</b>
              <button
                className="icon-btn"
                aria-label={tr("Remove " + s, "移除 " + s)}
                onClick={() => save(toggleWatch(symbols, s))}
              >
                <X size={15} />
              </button>
            </li>
          ))}
        </ul>
        <small>{tr("Prices from Yahoo Finance.", "行情来自 Yahoo Finance。")}</small>
      </div>
    </Sheet>
  );
}
