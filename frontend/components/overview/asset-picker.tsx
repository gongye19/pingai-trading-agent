import { Check, ChevronDown } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { cachedQuote, chartPriceType, entryAsset, entryLabel, money, overviewQuote, percent,
  quoteProvider, testnet, type Chart, type ChartRange } from "../../lib/api/market";
import { watchKey } from "../../lib/api/market-content";
import { workspaceScope } from "../../lib/api/research";
import { priceLabel } from "../../lib/api/sources";
import { Coin } from "../shared/art";
import { useText } from "../shared/language";
import type { ChartState } from "./use-market";

// Tickers only. A suggestion is neither a saved asset nor a price observation.
const popular = ["BTC", "ETH", "NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "META", "GOOGL",
  "SPY", "QQQ", "AMD", "SOL", "AVAX", "HYPE"];

export function useQuoteIntent() {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const cancel = () => clearTimeout(timer.current);
  useEffect(() => cancel, []);
  return {
    cancel,
    warm(symbol: string, range: ChartRange) {
      cancel();
      if (cachedQuote(symbol, range)) return;
      const scope = workspaceScope();
      timer.current = setTimeout(() => {
        if (!document.hidden && workspaceScope() === scope)
          void overviewQuote(symbol, range).catch(() => {}); // A click can retry.
      }, 180);
    },
  };
}

export function AssetPicker({ symbols, daily, symbol, chart, range, select }: {
  symbols: string[];
  daily: Record<string, ChartState>;
  symbol?: string;
  chart?: Chart;
  range: ChartRange;
  select: (value: string) => void;
}) {
  const tr = useText();
  const id = useId();
  const [active, highlight] = useState<string>();
  const open = !!active;
  const intent = useQuoteIntent();
  const trigger = useRef<HTMLButtonElement>(null);
  const saved = new Set(symbols.map(watchKey));
  const choices = [...symbols, ...popular.filter(s => !saved.has(s))];
  const index = choices.indexOf(active ?? "");
  const label = chart?.market === "spot" ? chart.name : symbol && entryLabel(symbol);
  const source = (s: string, c?: Chart) => testnet(s) ? "Testnet" : quoteProvider(s, c) ?? tr("Public", "公开行情");

  useEffect(() => {
    if (open) document.getElementById(id + index)?.scrollIntoView({ block: "nearest" });
  }, [open, id, index]);

  function close() {
    intent.cancel();
    highlight(undefined);
  }
  function pick(s: string) {
    close();
    select(s);
  }
  function move(s: string) {
    highlight(s);
    if (s !== symbol) intent.warm(s, range);
    else intent.cancel();
  }
  function keys(e: KeyboardEvent<HTMLButtonElement>) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const n = choices.length;
    switch (e.key) {
      case "Escape":
        if (!open) return;
        e.stopPropagation();
        close();
        break;
      case "ArrowUp":
      case "ArrowDown":
        move(open ? choices[(index + (e.key === "ArrowDown" ? 1 : n - 1)) % n] : symbol ?? choices[0]);
        break;
      case "Home": move(choices[0]); break;
      case "End": move(choices[n - 1]); break;
      case " ":
      case "Enter":
        if (!active) return;
        pick(active);
        break;
      default: {
        if (!/^[a-z0-9]$/i.test(e.key)) return;
        const match = [...choices.slice(index + 1), ...choices.slice(0, index + 1)]
          .find(s => entryLabel(s).toUpperCase().startsWith(e.key.toUpperCase()));
        if (match) move(match);
      }
    }
    e.preventDefault();
  }

  return (
    <>
      <button type="button" ref={trigger} className="symbol-picker" role="combobox"
        aria-label={tr("Select asset", "选择标的") + (label ? " · " + label : "")}
        aria-controls={open ? id : undefined} aria-expanded={open}
        aria-activedescendant={open ? id + index : undefined}
        onKeyDown={keys} onBlur={close}
        onClick={() => {
          trigger.current?.focus();
          if (open) close();
          else highlight(symbol ?? choices[0]);
        }}>
        {symbol ? <>
          <Coin asset={chart?.market === "spot" ? chart.name.split("/")[0] : entryAsset(symbol)} size={24} />
          <b title={label}>{label}</b>
          <span className="tag venue-tag">{source(symbol, chart)}</span>
        </> : <b>{tr("Popular assets", "热门标的")}</b>}
        <ChevronDown size={15} />
      </button>
      {open && (
        <div className="asset-list" id={id} role="listbox" aria-label={tr("Select asset", "选择标的")}
          onMouseDown={e => e.preventDefault()} onPointerLeave={intent.cancel}>
          {choices.map((s, i) => {
            const quote = daily[s]?.chart ?? cachedQuote(s, "1D");
            const type = quote && chartPriceType(quote);
            const group = i === symbols.length ? tr("Popular · Preview", "热门 · 预览")
              : i === 0 ? tr("Watchlist", "自选列表") : null;
            return (
              <div key={s} role="presentation">
                {group && <div className="asset-group" aria-hidden>{group}<span>1D</span></div>}
                <div role="option" id={id + i} data-symbol={s} aria-selected={s === symbol}
                  className={s === active ? "highlighted" : ""}
                  onMouseMove={() => { if (s !== active) move(s); }}
                  onClick={() => pick(s)}>
                  <Coin asset={entryAsset(s)} size={30} />
                  <span><b>{entryLabel(s)}</b>
                    <small>{source(s, quote)}{type && " · " + priceLabel(type, tr)}</small>
                  </span>
                  {quote ? (
                    <span title={quote.asOf}>
                      <b>{money(quote.price, quote.currency)}</b>
                      <small className={quote.changePct < 0 ? "neg" : "pos"}>
                        {quote.stale && <em>{tr("Stale", "旧数据")}</em>}{percent(quote.changePct)}
                      </small>
                    </span>
                  ) : <small>{daily[s]?.error ? tr("Unavailable", "暂无行情")
                    : symbols.includes(s) ? "…" : tr("View", "查看")}</small>}
                  {s === symbol && <Check size={16} aria-hidden />}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
