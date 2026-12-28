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
export type PriceType = "close" | "delayed" | "latest" | "mid";

export function priceLabel(type: PriceType | "crypto-intraday", tr: Translate) {
  switch (type) {
    case "close": return tr("Closing price", "收盘价");
    case "delayed": return tr("15 min delay", "延迟 15 分钟");
    case "crypto-intraday": return tr("Crypto intraday", "加密资产盘中");
    case "latest": return tr("May be delayed", "可能延迟");
    case "mid": return tr("Mid price", "中间价");
  }
}

// A daily observation may have a trading date only. Never shift it into another session.
export function quoteTime(asOf: string, tr: Translate) {
  if (/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return asOf;
  const time = new Date(asOf);
  return Number.isFinite(time.valueOf())
    ? time.toLocaleString(tr("en-US", "zh-CN"), { dateStyle: "short", timeStyle: "short" })
    : "—";
}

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

export function marketLabel(label: string, tr: Translate) {
  return label
    .replace("split-adjusted completed daily bars", tr("split-adjusted completed daily bars", "已收盘日线（仅调整拆股）"))
    .replace("completed daily bars", tr("completed daily bars", "已收盘日线"))
    .replace("GLOBAL_QUOTE close", tr("GLOBAL_QUOTE close", "GLOBAL_QUOTE 收盘价"))
    .replace("GLOBAL_QUOTE delayed 15 min", tr("GLOBAL_QUOTE delayed 15 min", "GLOBAL_QUOTE 延迟 15 分钟"))
    .replace("free headlines", tr("free headlines", "免费新闻"))
    .replace("headlines", tr("headlines", "新闻"));
}
