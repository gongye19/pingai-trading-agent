import { QuoteStatus } from "./quote-age";
import { useEffect, useId, useState, type KeyboardEvent } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  Plus,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import {
  chartRanges,
  entryAsset,
  entryLabel,
  overviewQuote,
  quoteProvider,
  money,
  percent,
  SEARCH_TEXT,
  searchMarkets,
  stamps,
  testnet,
  ticker,
  watchChange,
  WATCH_LIMIT,
  type Chart,
  type ChartRange,
  type Listing,
} from "../../lib/api/market";
import { Coin } from "../shared/art";
import { useText } from "../shared/language";
import { Sheet } from "../workspace/panels";
import { Plot } from "../shared/performance";
import { failure, useCharts, type ChartState } from "./use-market";

const since: Record<ChartRange, [string, string]> = {
  "1D": ["since previous close", "较前收盘"],
  "7D": ["past 7 days", "过去 7 天"],
  "30D": ["past 30 days", "过去 30 天"],
  "90D": ["past 90 days", "过去 90 天"],
  "5Y": ["past 5 years", "过去 5 年"],
};

// Testnet trades around the clock, so its 1D compares with 24 hours ago.
export function sinceText(chart: Chart, tr: ReturnType<typeof useText>) {
  if ((testnet(chart.symbol) || chart.venue === "hyperliquid-testnet") && chart.range === "1D")
    return tr("past 24 hours", "过去 24 小时");
  return chart.range === "1D" && !chart.previousClose
    ? tr("latest session", "最近交易时段")
    : tr(...since[chart.range]);
}

function Venue({ entry, chart }: { entry: string; chart?: Chart }) {
  const tr = useText();
  return (
    <span className="tag venue-tag">
      {testnet(entry) ? "Testnet" : quoteProvider(entry, chart) ?? tr("Public", "公开行情")}
    </span>
  );
}

export function chartProblem(
  state: ChartState | undefined,
  tr: ReturnType<typeof useText>,
  entry = "",
) {
  return state?.error === "unsupported"
    ? testnet(entry)
      ? tr("No longer listed on Hyperliquid Testnet", "Hyperliquid Testnet 已不再列出该市场")
      : tr("Ticker not supported", "不支持该代码")
    : state?.error === "empty"
      ? tr("No prices for this period", "该时段暂无价格")
      : tr("Market data unavailable", "行情暂不可用");
}

export function Watchlist({
  daily,
  symbols,
  initializing,
  choice,
  select,
  save,
  ask,
}: {
  daily: ReturnType<typeof useCharts>;
  symbols: string[];
  initializing: boolean;
  choice?: string;
  select: (symbol: string) => void;
  save: (change: ReturnType<typeof watchChange>) => void;
  ask: (question: string) => void;
}) {
  const tr = useText();
  const [range, setRange] = useState<ChartRange>("1D");
  const [editing, edit] = useState(false);
  const symbol = choice && symbols.includes(choice) ? choice : symbols[0];
  const history = useCharts(symbol && range !== "1D" ? [symbol] : [], range);
  const { data, retry } = range === "1D" ? daily : history;
  const state = symbol ? data[symbol] : undefined;
  const loading = !state;
  const chart = state?.chart;
  const provider = (s: string) => quoteProvider(s, data[s]?.chart);
  const editor = editing && (
    <WatchEditor symbols={symbols} quotes={data} save={save} close={() => edit(false)} />
  );
  if (initializing)
    return (
      <section className="card performance quotes" aria-busy="true">
        <h2>{tr("Watchlist")}</h2>
        <p className="empty" role="status">
          {tr("Loading prices…", "正在加载行情…")}
        </p>
      </section>
    );
  if (!symbol)
    return (
      <section className="card performance quotes">
        <h2>{tr("Watchlist")}</h2>
        <div className="empty stack">
          <p>
            {tr("Follow assets to see their prices here.", "添加想关注的标的，在这里查看行情。")}
          </p>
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
  const spot = chart?.market === "spot" && chart.symbol === symbol;
  const label = spot ? chart.name : entryLabel(symbol);
  const question = testnet(symbol)
    ? tr(
        `How is ${label} trading on Hyperliquid Testnet?`,
        `${label} 在 Hyperliquid Testnet 上走势如何？`,
      )
    : tr(`How is ${symbol} trading today?`, `${symbol} 今天的走势如何？`);
  return (
    <section className="card performance quotes">
      <div className="line quote-head">
        <div className="quote-choice">
          <h2>{tr("Watchlist")}</h2>
          <span className="divider" />
          <label className="symbol-picker">
            <Coin asset={spot ? chart.name.replace(/\/.*$/, "") : entryAsset(symbol)} size={24} />
            <b title={label}>{label}</b>
            <Venue entry={symbol} chart={chart} />
            <ChevronDown size={15} />
            <select
              aria-label={tr("Select asset", "选择标的")}
              value={symbol}
              onChange={(e) => select(e.target.value)}
            >
              {symbols.map((s) => (
                <option value={s} key={s}>
                  {entryLabel(s)} · {provider(s) ?? tr("Public", "公开行情")}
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
                onClick={() => ask(question)}
                aria-label={tr("Ask PingAI about " + label, "询问 PingAI：" + label)}
              >
                {money(chart.price, chart.currency)} <ChevronRight size={18} />
              </button>
              <div className="change">
                <span className={change < 0 ? "neg" : "pos"}>
                  <Icon size={16} />
                  {money(chart.change, chart.currency, true)} ({percent(chart.changePct)})
                </span>
                {sinceText(chart, tr)}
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
              <span>{chart.source || quoteProvider(symbol, chart)} · {chart.interval}</span>
              <time dateTime={chart.asOf}>
                {new Date(chart.asOf).toLocaleString(tr("en-US", "zh-CN"), {
                  dateStyle: "short",
                  timeStyle: "short",
                })}
              </time>
              <QuoteStatus chart={chart} />
            </small>
          )}
        </div>
      </div>
      {chart && chart.points.length > 1 ? (
        <Plot
          key={symbol + range + chart.asOf}
          chartLabel={tr(label + " price history", label + " 历史价格")}
          points={chart.points.map((p) => Number(p.price))}
          dates={stamps(chart, tr("en-US", "zh-CN"))}
          period="1D"
          asOf={Date.parse(chart.asOf)}
          currency={chart.currency}
        />
      ) : (
        <div className="plot quote-state" role={loading ? "status" : "alert"}>
          {loading ? (
            <p>{tr("Loading prices…", "正在加载行情…")}</p>
          ) : (
            <p>
              {chart
                ? tr("Not enough prices to draw", "价格点不足")
                : chartProblem(state, tr, symbol)}{" "}
              {state?.error === "unavailable" && (
                <button className="subtle" onClick={() => retry(symbol)}>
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
          <strong>{chart ? money(chart.open, chart.currency) : "—"}</strong>
        </div>
        <div>
          {tr("High", "区间最高")}
          <strong>{chart ? money(chart.high, chart.currency) : "—"}</strong>
        </div>
        <div>
          {tr("Low", "区间最低")}
          <strong>{chart ? money(chart.low, chart.currency) : "—"}</strong>
        </div>
      </div>
      {editor}
    </section>
  );
}

type Option = { id: string; label: string; detail: string; listing?: Listing };

// Search Hyperliquid Testnet as the person types and add a result with a click or Enter.
// A public ticker is checked only when the user picks the last row.
function WatchEditor({
  symbols,
  quotes,
  save,
  close,
}: {
  symbols: string[];
  quotes: Record<string, ChartState>;
  save: (change: ReturnType<typeof watchChange>) => void;
  close: () => void;
}) {
  const tr = useText();
  const list = useId();
  const [value, set] = useState("");
  const [found, setFound] = useState<{ q: string; markets?: Listing[]; more?: number }>({ q: "" });
  const [active, setActive] = useState(-1);
  const [attempt, retry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const full = symbols.length >= WATCH_LIMIT;
  const q = value.trim();
  const valid = !q || SEARCH_TEXT.test(q);
  useEffect(() => {
    if (!q || !valid || full) return;
    let live = true;
    const timer = setTimeout(() => {
      searchMarkets(q).then(
        (r) => live && setFound({ q, markets: r.markets, more: r.more }),
        () => live && setFound({ q }),
      );
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [q, valid, full, attempt]);
  const current = found.q === q && q ? found : undefined;
  const searching = !!q && valid && !full && !current;
  const symbol = ticker(q);
  const options: Option[] = [
    ...(current?.markets ?? []).map((m) => ({
      id: m.id,
      label: m.name,
      listing: m,
      detail: [
        m.kind === "perp" ? tr("Perp", "永续") : tr("Spot", "现货"),
        m.kind === "spot" && m.coin !== m.name ? m.coin : "",
        m.dex !== "main" && m.kind === "perp" ? m.dex : "",
        m.quote,
        m.maxLeverage ? m.maxLeverage + "×" : "",
        m.isolatedOnly ? tr("isolated only", "仅逐仓") : "",
      ]
        .filter(Boolean)
        .join(" · "),
    })),
    ...(symbol && !searching
      ? [{ id: symbol, label: symbol, detail: tr("Check public prices", "核对公开行情") }]
      : []),
  ];
  const open = !full && !!q && options.length > 0;
  const shown = active < options.length ? active : -1;
  useEffect(() => {
    if (shown >= 0)
      document.getElementById(list + "-" + shown)?.scrollIntoView({ block: "nearest" });
  }, [list, shown]);

  async function pick(option: Option) {
    const label =
      option.label === entryLabel(option.id)
        ? option.label
        : `${option.label} (${entryLabel(option.id)})`;
    if (symbols.includes(option.id))
      return setError(tr("Already on your watchlist.", "已在自选中。"));
    setError("");
    if (!option.listing) {
      // Share this check with the dashboard when the watchlist updates.
      setBusy(true);
      try {
        await overviewQuote(option.id, "1D");
      } catch (e) {
        const error = failure(e);
        return setError(
          error === "empty"
            ? tr(
                `No public prices for ${label}.`,
                `没有 ${label} 的价格。`,
              )
            : chartProblem({ error }, tr),
        );
      } finally {
        setBusy(false);
      }
    }
    save(watchChange(option.id, true));
    set("");
    setActive(-1);
    setNote(tr(`Added ${label}.`, `已添加 ${label}。`));
  }

  function keys(e: KeyboardEvent<HTMLInputElement>) {
    if (e.nativeEvent.isComposing) return;
    const n = options.length;
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && open) {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive(shown < 0 ? (step > 0 ? 0 : n - 1) : (shown + step + n) % n);
    } else if (e.key === "Enter") {
      e.preventDefault();
      // Never select the public ticker on an early Enter or a failed Testnet lookup.
      if (open && !busy && (shown >= 0 || current?.markets)) void pick(options[Math.max(shown, 0)]);
    } else if (e.key === "Escape" && value) {
      // Clear the search first; a second Escape closes the sheet.
      e.preventDefault();
      e.stopPropagation();
      set("");
      setActive(-1);
    }
  }

  function status() {
    if (full)
      return tr(
        `Up to ${WATCH_LIMIT} entries. Remove one to add another.`,
        `最多 ${WATCH_LIMIT} 个，先移除一个再添加。`,
      );
    if (busy) return tr("Checking…", "正在核对…");
    if (!q)
      return (
        note ||
        tr(
          "Type a ticker or market, e.g. BTC, NVDA or xyz:.",
          "输入代码或市场，例如 BTC、NVDA 或 xyz:。",
        )
      );
    if (!valid)
      return tr(
        "Use letters, digits, spaces or . : / @ _ -",
        "只能使用字母、数字、空格或 . : / @ _ -",
      );
    if (searching) return tr("Searching Hyperliquid Testnet…", "正在搜索 Hyperliquid Testnet…");
    if (!current?.markets)
      return tr("Hyperliquid Testnet search unavailable.", "Hyperliquid Testnet 搜索暂不可用。");
    const { markets, more } = current;
    if (!markets.length)
      return tr(
        `No Hyperliquid Testnet market matches “${q}”.`,
        `Hyperliquid Testnet 没有匹配“${q}”的市场。`,
      );
    return more
      ? tr(
          `${markets.length} Testnet markets shown, ${more} more. Keep typing to narrow.`,
          `显示 ${markets.length} 个 Testnet 市场，另有 ${more} 个，继续输入可缩小范围。`,
        )
      : tr(
          markets.length === 1 ? "1 Testnet market." : `${markets.length} Testnet markets.`,
          `${markets.length} 个 Testnet 市场。`,
        );
  }
  return (
    <Sheet title={tr("Edit watchlist")} close={close}>
      <div className="sheet-body stack watch-editor">
        <div className="watch-search">
          <Search size={15} aria-hidden="true" />
          <input
            role="combobox"
            aria-label={tr("Search markets", "搜索市场")}
            aria-expanded={open}
            aria-controls={list}
            aria-autocomplete="list"
            aria-activedescendant={open && shown >= 0 ? list + "-" + shown : undefined}
            placeholder={tr("BTC, NVDA, xyz:NVDA", "BTC、NVDA、xyz:NVDA")}
            value={value}
            maxLength={40}
            autoComplete="off"
            spellCheck={false}
            disabled={busy || full}
            onChange={(e) => {
              set(e.target.value);
              setActive(-1);
              setError("");
              setNote("");
            }}
            onKeyDown={keys}
          />
        </div>
        <div className="watch-search-state">
          <small role="status">{status()}</small>
          {q && valid && current && !current.markets && (
            <button
              className="subtle"
              onClick={() => {
                setFound({ q: "" });
                setActive(-1);
                retry((n) => n + 1);
              }}
            >
              {tr("Retry", "重试")}
            </button>
          )}
        </div>
        {error && <small role="alert">{error}</small>}
        {open && (
          <ul
            className="watch-results"
            role="listbox"
            id={list}
            aria-label={tr("Matching markets", "匹配的市场")}
          >
            {options.map((o, i) => {
              const added = symbols.includes(o.id);
              return (
                <li
                  key={o.id}
                  id={list + "-" + i}
                  role="option"
                  aria-selected={i === shown}
                  aria-disabled={added || undefined}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseMove={() => setActive(i)}
                  onClick={() => !busy && void pick(o)}
                >
                  <Coin asset={entryAsset(o.id)} size={24} />
                  <span>
                    <b>{o.label}</b>
                    <small>{o.detail}</small>
                  </span>
                  {added && <small>{tr("Added", "已添加")}</small>}
                  <span className="tag venue-tag">
                    {o.listing ? "Hyperliquid Testnet" : tr("Public", "公开行情")}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
        <ul className="watch-symbols">
          {symbols.map((s) => (
            <li key={s}>
              <Coin asset={entryAsset(s)} size={24} />
              <b>{entryLabel(s)}</b>
              <Venue entry={s} chart={quotes[s]?.chart} />
              <button
                className="icon-btn"
                aria-label={tr("Remove " + entryLabel(s), "移除 " + entryLabel(s))}
                onClick={() => save(watchChange(s, false))}
              >
                <X size={15} />
              </button>
            </li>
          ))}
        </ul>
        <small>
          {tr(
            "Choose a Hyperliquid Testnet market or check a public ticker in the last row.",
            "选择 Hyperliquid Testnet 市场，或在末行核对公开行情代码。",
          )}
        </small>
      </div>
    </Sheet>
  );
}
