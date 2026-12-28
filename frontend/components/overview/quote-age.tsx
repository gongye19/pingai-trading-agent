import type { Chart } from "../../lib/api/market";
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
