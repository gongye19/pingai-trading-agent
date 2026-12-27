import type { Ledger, Execution } from "../api/performance";
import type { Chart } from "../api/market";

import type { WorkItem } from "../api/operations";

export type Profit = "all" | "profit" | "loss";

export function runningItems(
  items: WorkItem[],
  address?: string,
  query = "",
  profit: Profit = "all",
) {
  const term = query.trim().toLowerCase();
  return items.filter(
    ({ state, kind, id, source_id, spec, testnet }) =>
      !!address &&
      state === "active" &&
      kind === "strategy" &&
      !!spec.symbol &&
      !id.startsWith("sample-") &&
      !source_id?.startsWith("sample-") &&
      spec.executionMode === "testnet" &&
      spec.account?.toLowerCase() === address.toLowerCase() &&
      [spec.name, spec.symbol, spec.condition].join(" ").toLowerCase().includes(term) &&
      (profit === "all" ||
        (profit === "profit" ? Number(testnet?.net) > 0 : Number(testnet?.net) < 0)),
  );
}

const periods = { "1D": 300000, "7D": 3600000, "30D": 14400000, "90D": 86400000 };
export type Period = keyof typeof periods;
export type Bar = {
  t: number;
  open: number;
  high: number;
  low: number;
  close: number;
  net: number | null;
  trades: Execution[];
  gap: boolean;
};

// Use [start, end), including the earlier position but never assigning a fill
// from a missing interval to the next bar, or marking a trade before it occurred.
export function observedBars(chart: Chart, ledger: Ledger, period: Period): Bar[] {
  const step = periods[period];
  const asOf = Date.parse(chart.asOf);
  if (
    chart.venue !== "hyperliquid-testnet" ||
    chart.market !== "perp" ||
    chart.symbol !== "hl:" + ledger.symbol ||
    chart.range !== period ||
    !Number.isFinite(asOf) ||
    !Array.isArray(chart.points) ||
    !chart.points.length
  )
    return [];
  const bars: Bar[] = [];
  let cursor = 0;
  for (const p of chart.points) {
    const t = Date.parse(p.t),
      open = Number(p.open),
      high = Number(p.high),
      low = Number(p.low),
      close = Number(p.price);
    const previous = bars.at(-1);
    if (
      !Number.isFinite(t) ||
      t > asOf ||
      (previous && t < previous.t + step) ||
      ![open, high, low, close].every((n) => Number.isFinite(n) && n > 0) ||
      low > Math.min(open, close) ||
      high < Math.max(open, close)
    )
      return [];
    const trades: Execution[] = [];
    while (
      cursor < ledger.fills.length &&
      ledger.fills[cursor].time < t + step &&
      ledger.fills[cursor].time <= asOf
    ) {
      const fill = ledger.fills[cursor++];
      if (fill.time >= t) trades.push(fill);
    }
    const last = ledger.fills[cursor - 1];
    const net = ledger.complete && last ? Number(last.cash) + Number(last.quantity) * close : null;
    bars.push({
      t,
      open,
      high,
      low,
      close,
      net: net !== null && Number.isFinite(net) ? net : null,
      trades,
      gap: !!previous && t > previous.t + step,
    });
  }
  return bars;
}
