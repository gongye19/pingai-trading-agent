export function plotDate(dates: string[], pointCount: number, fraction: number) {
  // Quotes have one timestamp per point. Backtests begin with an undated balance.
  if (dates.length === pointCount) return dates[Math.round(fraction * (pointCount - 1))];
  return dates[Math.max(0, Math.round(fraction * dates.length) - 1)];
}
