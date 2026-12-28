import { ArrowUpRight, Sparkles } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import { cryptoTicker, marketNews } from "../../lib/api/market-content";
import { entryLabel, testnet } from "../../lib/api/market";
import { fallbackText, sourceName } from "../../lib/api/sources";
import { useText } from "../shared/language";
import { useMarketRead } from "./use-market";

export function MarketNews({ symbol, initializing, analyze }: {
  symbol?: string;
  initializing: boolean;
  analyze: (symbol: string, question: string) => void;
}) {
  const tr = useText();
  const selected = symbol && !testnet(symbol) && !initializing ? symbol : "";
  const coin = cryptoTicker(selected);
  const asset = coin ? tr("the cryptocurrency ", "加密资产 ") + coin[1] + " (" + coin[0] + ")" : selected;
  const { data, loading, failed, retry } = useMarketRead(selected, marketNews, 120);
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = list.current;
    if (!el) return;
    const sync = () => el.toggleAttribute("data-more", el.scrollHeight - el.clientHeight - el.scrollTop > 1);
    sync();
    const resize = new ResizeObserver(sync);
    resize.observe(el);
    el.addEventListener("scroll", sync, { passive: true });
    return () => {
      resize.disconnect();
      el.removeEventListener("scroll", sync);
    };
  }, [data]);
  const fallback = data?.venue === "yahoo" && data.fallbackReason
    ? fallbackText(data.fallbackReason, tr) : undefined;
  const date = new Intl.DateTimeFormat(tr("en-US", "zh-CN"), {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC",
  });
  const hint = initializing || loading ? tr("Loading news…", "正在加载新闻…")
    : !symbol ? tr("Add a public ticker to see its news.", "添加公开行情代码后可查看相关新闻。")
    : testnet(symbol) ? tr("News is unavailable for Testnet markets. Select a public ticker.",
      "Testnet 市场不提供新闻，请选择公开行情代码。")
    : failed ? tr("News unavailable.", "新闻暂不可用。")
    : tr("No recent news for this ticker.", "该标的暂无近期新闻。");

  return (
    <div className="brief-content market-news" aria-busy={loading || initializing}>
      {symbol && !initializing && (
        <div className="news-source">
          <b>{entryLabel(symbol)}</b>
          {testnet(symbol) ? "Hyperliquid Testnet" : data && <span title={data.source}>{sourceName(data.venue)}</span>}
          {fallback && <span className="quote-fallback" role="note" tabIndex={0}
            aria-label={fallback} title={fallback}>{tr("Fallback", "已回退")}</span>}
        </div>
      )}
      {data?.results.length ? (
        <>
          <div className="news-list" ref={list}>
            {data.results.map(article => (
              <a key={article.url} href={article.url} target="_blank" rel="noopener noreferrer">
                <small>
                  <span>{article.publisher}</span>
                  <time dateTime={article.published} title={article.published}>
                    {date.format(new Date(article.published))} UTC
                  </time>
                  <ArrowUpRight size={14} aria-hidden />
                </small>
                <strong>{article.title}</strong>
              </a>
            ))}
          </div>
          <button type="button" className="secondary" data-analyze-news
            onClick={() => analyze(selected, tr(
              `Analyze recent news about ${asset}. Cite the sources and publication dates, and explain what could affect its price.`,
              `请分析 ${asset} 的近期新闻，列出来源和发布时间，并说明哪些因素可能影响价格。`,
            ))}>
            <Sparkles size={15} />{tr("Analyze news with AI", "用 AI 分析新闻")}
          </button>
        </>
      ) : (
        <div className="news-empty" role="status">
          {hint}
          {failed && <button type="button" className="subtle" onClick={retry}>{tr("Retry", "重试")}</button>}
        </div>
      )}
    </div>
  );
}
