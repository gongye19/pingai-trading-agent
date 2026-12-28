import { chartAsOf, chartPriceType, quoteProvider, type Chart } from "../../lib/api/market";
import { fallbackText, priceLabel, quoteTime } from "../../lib/api/sources";
import { useText } from "../shared/language";

export function QuoteTime({ chart }: { chart: Chart }) {
  const tr = useText();
  const at = chartAsOf(chart);
  if (!at) return null;
  const label = at.length === 10 ? tr("Trading day", "交易日") : tr("Market time", "行情时间");
  return (
    <time dateTime={at} title={label + " · " + at}>
      {quoteTime(at, tr)}
    </time>
  );
}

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
  const type = chartPriceType(chart);
  const fallback = source === "Yahoo Finance" && chart.fallbackReason
    ? fallbackText(chart.fallbackReason, tr) : undefined;
  return (
    <>
      {type && <span>{priceLabel(type, tr)}</span>}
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
