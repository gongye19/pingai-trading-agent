import type { Candle } from "../local/candles";

// The server ledger starts with an undated balance, then one close per bar.
// "day" counts calendar days and may skip holidays, so it is not an array offset.
export function closingPnL(points: number[] | undefined, candles: Candle[]) {
  if (!candles.length || !points?.length || !points.every(Number.isFinite)) return;
  if (points.length === candles.length + 1) return points.slice(1);
  if (points.length === candles.length) return points;
}

// Entries are sells on a short strategy. Use the same sides as the chart markers.
export function tradeCounts(
  run: { candles?: Candle[]; fills: unknown[]; exits: number },
  short: boolean,
) {
  const trades = run.candles?.flatMap((c) => c.trades);
  if (trades?.length) {
    const buys = trades.filter((t) => t.side === "buy").length;
    return { buys, sells: trades.length - buys };
  }
  return short
    ? { buys: run.exits, sells: run.fills.length }
    : { buys: run.fills.length, sells: run.exits };
}

export function tradingAxis(width: number, count: number, values: number[]) {
  // Both charts reserve the larger label gutter, including space for an edge marker.
  const digits = Math.max(...values.map((n) => n.toFixed(2).length));
  const left = 12;
  const right = Math.max(left + 1, width - Math.max(54, digits * 7.6 + 17));
  const step = (right - left) / Math.max(1, count - 1);
  const x = (index: number) => (count === 1 ? (left + right) / 2 : left + step * index);
  const indexAt = (pixel: number) =>
    Math.max(0, Math.min(count - 1, Math.round((pixel - left) / step)));
  // Use a whole number of sessions between ticks, leaving room for edge labels.
  const intervals = Math.floor((count - 1) / Math.ceil(85 / step));
  const labels = Math.min(count, 9, Math.max(2, intervals + 1));
  const ticks = Array.from({ length: labels }, (_, i) =>
    Math.round(((count - 1) * i) / Math.max(1, labels - 1)),
  );
  return { left, right, step, x, indexAt, ticks };
}
