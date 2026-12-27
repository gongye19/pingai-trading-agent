import type { WorkItem } from "../api/operations";

export type TrackingSelection = {
  symbol: string[];
  side: string[];
  state: string[];
};
export const noFilters: TrackingSelection = { symbol: [], side: [], state: [] };

// The exact market code distinguishes symbols with the same display name.
export function filterTracking(rows: WorkItem[], filters: TrackingSelection) {
  const { symbol, side, state } = filters;
  return rows.filter(
    (item) =>
      (!symbol.length || symbol.includes(item.spec.symbol ?? "")) &&
      (!side.length || side.includes(item.spec.side ?? "")) &&
      (!state.length || state.includes(item.state)),
  );
}
