import { quoteProvider, type Chart } from "../../lib/api/market";
import { fallbackText } from "../../lib/api/sources";
import { useText } from "../shared/language";

export function QuoteAge({ chart }: { chart: Chart }) {
  const tr = useText();
  if (!chart.stale) return null;
  const at = chart.fetchedAt;
  return (
    <span className="quote-age">
      {tr("Stale data", "旧数据")}
      {at && Number.isFinite(Date.parse(at)) && (
        <time dateTime={at} title={new Date(at).toLocaleString(tr("en-US", "zh-CN"))}>
          {tr(" · fetched ", " · 读取于 ")}
          {new Date(at).toLocaleTimeString(tr("en-US", "zh-CN"), { timeStyle: "short" })}
        </time>
      )}
    </span>
  );
}

export function QuoteStatus({ chart, inButton }: { chart: Chart; inButton?: boolean }) {
  const tr = useText();
  const source = quoteProvider(chart.symbol, chart);
  const fallback = source === "Yahoo Finance" && chart.fallbackReason
    ? fallbackText(chart.fallbackReason, tr) : undefined;
  return (
    <>
      {source === "Alpha Vantage" && <span>{tr("Closing price", "收盘价")}</span>}
      {source === "Yahoo Finance" && !chart.stale && (
        <span>{tr("May be delayed", "可能延迟")}</span>
      )}
      {fallback && (
        <span className="quote-fallback" role="note" tabIndex={inButton ? undefined : 0}
          title={fallback} aria-label={fallback}>
          {tr("Fallback", "已回退")}
        </span>
      )}
      <QuoteAge chart={chart} />
    </>
  );
}
