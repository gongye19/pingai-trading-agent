import type { Trial } from "../../lib/local/studio";

export type Outcome = "all" | "profit" | "loss" | "flat";

// A missing result is not a zero-return experiment. Use only the requested window.
export function matchesOutcome(trial: Trial, filter: Outcome) {
  if (filter === "all") return true;
  const net = trial.result?.net;
  if (trial.state !== "Completed" || net == null || !Number.isFinite(net)) return false;
  return filter === "profit" ? net > 0 : filter === "loss" ? net < 0 : net === 0;
}

// A partial historical record may lack a date. Never translate an absent value.
export function trialStamp(date: string | undefined, when: (time: string) => string) {
  return date ? " · " + when(date) : "";
}

// Entry lookback and holding period are part of the rule, not the user's test window.
export function backtestRules(tr: (en: string, zh: string) => string) {
  return [
    {
      title: tr("BTC breakout", "BTC 突破"),
      trigger: tr(
        "BTC closes above the highest close of the previous 20 sessions",
        "BTC 收盘价突破此前 20 个交易日的最高收盘价",
      ),
    },
    {
      title: tr("ETH mean reversion", "ETH 均值回归"),
      trigger: tr(
        "ETH closes at least 5% below the average close of the previous 20 sessions",
        "ETH 收盘价比此前 20 个交易日的平均收盘价低至少 5%",
      ),
    },
  ].map(({ title, trigger }) => ({
    title,
    trigger,
    draft: tr(
      "First ask me which historical window to backtest and wait for my reply. " +
        "Use Hyperliquid Testnet daily bars for a historical simulation only. " +
        "When " +
        trigger +
        ", enter long at the next open and exit at the open after 5 sessions. " +
        "Only use the first signal in a streak. Do not publish or send orders.",
      "请先问我想回测哪个时间区间，等我回答后再开始。仅用 Hyperliquid Testnet 日线做历史回测。" +
        trigger +
        "时，在下一交易日开盘做多，持有 5 个交易日后在开盘时平仓。连续满足条件时只取首次信号。不发布，不下单。",
    ),
  }));
}
