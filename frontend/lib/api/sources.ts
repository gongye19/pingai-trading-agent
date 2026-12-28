// A provider identifies the returned data, not the instrument's trading venue.
export type PriceVenue = "alpha-vantage" | "yahoo" | "hyperliquid-testnet";

export function sourceName(source?: string) {
  switch (source) {
    case "alpha-vantage": return "Alpha Vantage";
    case "yahoo": return "Yahoo Finance";
    case "hyperliquid":
    case "hyperliquid-testnet": return "Hyperliquid Testnet";
    default: return source?.trim() || "—";
  }
}

type Translate = (en: string, zh: string) => string;
const reasons = {
  no_access: ["No access to this interval", "无此周期权限"],
  limit: ["Request limit", "请求受限"],
  unavailable: ["Source unavailable", "来源暂不可用"],
  out_of_date: ["Outdated prices", "行情过期"],
  incomplete: ["Incomplete history", "历史区间不足"],
  split: ["Possible split", "可能有拆股"],
  unsupported_symbol: ["Unsupported ticker", "不支持该代码"],
  no_data: ["No usable data", "无可用数据"],
} as const;
export type FallbackReason = keyof typeof reasons;

export function fallbackText(reason: string, tr: Translate) {
  const label = Object.hasOwn(reasons, reason) ? reasons[reason as FallbackReason] : reasons.unavailable;
  return tr("Fallback from Alpha Vantage", "从 Alpha Vantage 回退") + " · " + tr(label[0], label[1]);
}

// Keep only public source labels. Testnet account and order tools share the venue name.
export function marketSources(sources?: string[]) {
  if (!Array.isArray(sources)) return;
  const labels = new Set(sources.filter((s) => typeof s === "string" && (
    /^(Alpha Vantage|Yahoo Finance)(?: search| · [a-zA-Z0-9 ._():^,·-]{1,100})?$/.test(s) ||
    /^Hyperliquid Testnet(?: · (mid|completed daily bars|candleSnapshot|fundingHistory|l2Book))?$/.test(s)
  )));
  return labels.size ? [...labels] : undefined;
}
