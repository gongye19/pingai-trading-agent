import { AssetPicker, useQuoteIntent } from "./asset-picker";
import { QuoteStatus, QuoteTime } from "./quote-age";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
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
} from "../../lib/api/market";
import { Coin } from "../shared/art";
import { useText } from "../shared/language";
import { Sheet } from "../workspace/panels";
import { Plot } from "../shared/performance";
import { workspaceScope } from "../../lib/api/research";
import { cryptoTicker, publicCoin, searchSymbols, SYMBOL_QUERY, watchKey } from "../../lib/api/market-content";
import { fallbackText, sourceName } from "../../lib/api/sources";
import { failure, useCharts, useMarketRead, type ChartState } from "./use-market";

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
  symbol,
  select,
  save,
  ask,
}: {
  daily: ReturnType<typeof useCharts>;
  symbols: string[];
  initializing: boolean;
  symbol?: string;
  select: (symbol: string) => void;
  save: (change: ReturnType<typeof watchChange>) => void;
  ask: (question: string) => void;
}) {
  const tr = useText();
  const [range, setRange] = useState<ChartRange>("1D");
  const [editing, edit] = useState(false);
  const intent = useQuoteIntent();
  const preview = !!symbol && !symbols.includes(symbol);
  const history = useCharts(symbol && (preview || range !== "1D") ? [symbol] : [], range);
  const { data, retry } = !preview && range === "1D" ? daily : history;
  const state = symbol ? data[symbol] : undefined;
  const loading = !state;
  const chart = state?.chart;
  const picker = <AssetPicker symbols={symbols} daily={daily.data} symbol={symbol}
    chart={chart} range={range} select={select} />;
  const editor = editing && (
    <WatchEditor symbols={symbols} quotes={{ ...daily.data, ...data }} save={save} close={() => edit(false)} />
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
        <div className="line quote-head"><div className="quote-choice">
          <h2>{tr("Watchlist")}</h2><span className="divider" />{picker}
        </div></div>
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
          {picker}
          {preview && (symbols.length < WATCH_LIMIT ? (
            <button className="subtle preview-add" disabled={!chart || !(Number(chart.price) > 0) || !chart.points.length}
              onClick={() => save(watchChange(symbol, true))}>
              <Plus size={14} />{tr("Add to watchlist", "加入自选")}
            </button>
          ) : <small>{tr("Watchlist full", "自选已满")}</small>)}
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
              <button key={r} data-range={r} aria-pressed={range === r}
                onPointerEnter={() => intent.warm(symbol, r)} onPointerLeave={intent.cancel}
                onFocus={() => intent.warm(symbol, r)} onBlur={intent.cancel}
                onClick={() => { intent.cancel(); setRange(r); }}>
                {r}
              </button>
            ))}
          </div>
          {chart && (
            <small className="quote-source">
              <span>{chart.source || quoteProvider(symbol, chart)} · {chart.interval}</span>
              <QuoteTime chart={chart} />
              <QuoteStatus chart={chart} />
              {state?.error && <button className="subtle" onClick={() => retry(symbol)}>{tr("Retry", "重试")}</button>}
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
        <div className="plot quote-state" aria-busy={loading} role={loading ? "status" : "alert"}>
          {loading ? (
            <p>{label} · {range} · {tr("Loading prices…", "正在加载行情…")}</p>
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

type Option = { id: string; label: string; detail: string; source: string; sourceTitle?: string };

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
  const [active, setActive] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const full = symbols.length >= WATCH_LIMIT;
  const q = full ? "" : value.trim();
  const testQuery = q.replace(/^hl:/, "");
  const markets = useMarketRead(SEARCH_TEXT.test(testQuery) ? testQuery : "", searchMarkets, 260);
  const securities = useMarketRead(SYMBOL_QUERY.test(q) ? q : "", searchSymbols, 260);
  const coin = publicCoin(q);
  const symbol = ticker(q);
  const options: Option[] = [];
  if (coin) {
    const [id, name] = coin;
    options.push({ id, label: id, detail: name + " · USD", source: tr("Crypto", "加密资产") });
  }
  if (securities.data) {
    const { source, venue, fallbackReason, results } = securities.data;
    const sourceTitle = fallbackReason ? source + " · " + fallbackText(fallbackReason, tr) : source;
    for (const row of results)
      options.push({ id: row.symbol, label: row.symbol, detail: row.name, source: sourceName(venue), sourceTitle });
  }
  for (const m of markets.data?.markets ?? []) {
    options.push({
      id: m.id,
      label: m.name,
      source: "Hyperliquid Testnet",
      detail: [
        m.kind === "perp" ? tr("Perp", "永续") : tr("Spot", "现货"),
        m.kind === "spot" && m.coin !== m.name ? m.coin : "",
        m.dex !== "main" && m.kind === "perp" ? m.dex : "",
        m.quote,
        m.maxLeverage ? m.maxLeverage + "×" : "",
        m.isolatedOnly ? tr("isolated only", "仅逐仓") : "",
      ].filter(Boolean).join(" · "),
    });
  }
  if (symbol && !coin && !securities.loading && !markets.loading && !options.some(o => o.id === symbol))
    options.push({ id: symbol, label: symbol, detail: tr("Check exact ticker", "核对手输代码"),
      source: tr("Public", "公开行情") });

  const open = options.length > 0;
  const shown = options.findIndex(o => o.id === active);
  useEffect(() => {
    if (shown >= 0)
      document.getElementById(list + "-" + shown)?.scrollIntoView({ block: "nearest" });
  }, [list, shown]);

  function clear(text = "") {
    set(text);
    setActive("");
    setError("");
    setNote("");
  }

  async function pick(option: Option) {
    if (busy) return;
    const label = option.label === entryLabel(option.id)
      ? option.label : option.label + " (" + entryLabel(option.id) + ")";
    if (symbols.some(s => watchKey(s) === watchKey(option.id)))
      return setError(tr("Already on your watchlist.", "已在自选中。"));
    setError("");
    if (!testnet(option.id)) {
      const scope = workspaceScope();
      setBusy(true);
      try {
        const { chart } = await overviewQuote(option.id, "1D");
        if (!input.current || scope !== workspaceScope()) return;
        if (chart.symbol !== option.id || chart.venue === "hyperliquid-testnet" ||
            !chart.points?.length || !(Number(chart.price) > 0) ||
            (cryptoTicker(option.id) && chart.market !== "crypto"))
          return setError(tr("Could not verify this ticker.", "无法核实该代码。"));
      } catch (e) {
        const error = failure(e);
        return setError(error === "empty"
          ? tr(`No public prices for ${label}.`, `没有 ${label} 的价格。`)
          : chartProblem({ error }, tr));
      } finally {
        setBusy(false);
      }
    }
    save(watchChange(option.id, true));
    clear();
    setNote(tr(`Added ${label}.`, `已添加 ${label}。`));
    input.current?.focus();
  }

  function keys(e: KeyboardEvent<HTMLInputElement>) {
    if (e.nativeEvent.isComposing) return;
    if (busy && e.key !== "Escape") return;
    const n = options.length;
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && open) {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      const index = shown < 0 ? (step > 0 ? 0 : n - 1) : (shown + step + n) % n;
      setActive(options[index].id);
    } else if (e.key === "Enter") {
      e.preventDefault();
      // Company names may also be tickers. Always require a deliberate selection.
      if (shown >= 0) void pick(options[shown]);
    } else if (e.key === "Escape" && value && !busy) {
      e.preventDefault();
      e.stopPropagation();
      clear();
    }
  }

  function status() {
    if (full) return tr(`Up to ${WATCH_LIMIT} entries. Remove one to add another.`,
      `最多 ${WATCH_LIMIT} 个，先移除一个再添加。`);
    if (busy) return tr("Checking prices…", "正在核对行情…");
    if (!q) return note || tr("Search by company, ticker or crypto name.", "搜索公司名称、代码或加密资产。");
    if (!SYMBOL_QUERY.test(q) && !SEARCH_TEXT.test(testQuery) && !symbol)
      return tr("Use an English company name or ticker, e.g. Nvidia or NVDA.", "请输入英文公司名或代码，例如 Nvidia 或 NVDA。");
    if (securities.loading || markets.loading)
      return tr("Searching ", "正在搜索 ") + [securities.loading && tr("public prices", "公开行情"),
        markets.loading && "Testnet"].filter(Boolean).join(" · ") + "…";
    if (securities.failed && markets.failed)
      return tr("Market search unavailable.", "市场搜索暂不可用。");
    if (securities.failed) return tr("Public search unavailable.", "公开行情搜索暂不可用。");
    if (markets.failed) return tr("Testnet search unavailable.", "Testnet 搜索暂不可用。");
    if (!open) return tr("No matching markets.", "没有匹配的市场。");
    if (!securities.data?.results.length && !markets.data?.markets.length && !coin)
      return tr("No matches. Check the exact ticker below.", "没有匹配结果，可核对下方手输代码。");
    return tr("Select a result or use ↑ ↓ and Enter.", "点击结果，或用 ↑ ↓ 选择后回车。");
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
            ref={input}
            placeholder={tr("Nvidia, Bitcoin, xyz:NVDA…", "Nvidia、Bitcoin、xyz:NVDA…")}
            value={value}
            maxLength={40}
            autoComplete="off"
            spellCheck={false}
            readOnly={busy}
            disabled={full}
            onChange={(e) => clear(e.target.value)}
            onKeyDown={keys}
          />
        </div>
        <div className="watch-search-state">
          <small role="status">{status()}</small>
          {(securities.failed || markets.failed) && (
            <button type="button" className="subtle" onClick={() => {
              if (securities.failed) securities.retry();
              if (markets.failed) markets.retry();
            }}>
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
              const added = symbols.some(s => watchKey(s) === watchKey(o.id));
              return (
                <li
                  key={o.id}
                  data-symbol={o.id}
                  id={list + "-" + i}
                  role="option"
                  aria-selected={i === shown}
                  aria-disabled={added || undefined}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => !busy && void pick(o)}
                >
                  <Coin asset={entryAsset(o.id)} size={24} />
                  <span>
                    <b>{o.label}</b>
                    <small>{o.detail}</small>
                  </span>
                  {added && <small>{tr("Added", "已添加")}</small>}
                  <span className="tag venue-tag" title={o.sourceTitle ?? o.source}>
                    {o.source}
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
                disabled={busy}
                aria-label={tr("Remove " + entryLabel(s), "移除 " + entryLabel(s))}
                onClick={() => save(watchChange(s, false))}
              >
                <X size={15} />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Sheet>
  );
}
