import { useEffect, useState } from "react";
import { marketChart, type Chart, type ChartRange } from "../../lib/api/market";
import { ApiError } from "../../lib/api/research";

export type ChartState = { chart?: Chart; error?: "unsupported" | "empty" | "unavailable" };

export function failure(error: unknown): ChartState["error"] {
  const status = error instanceof ApiError ? error.status : 0;
  return status === 422 ? "unsupported" : status === 404 ? "empty" : "unavailable";
}

// Charts for each symbol, refreshed while the page is visible. Results for another
// set of symbols or another range are never shown as the current ones.
export function useCharts(symbols: string[], range: ChartRange) {
  const key = symbols.join(",") + "|" + range;
  const [state, set] = useState<{ key: string; data: Record<string, ChartState> }>({
    key: "",
    data: {},
  });
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (!symbols.length) return;
    let live = true;
    const load = async () => {
      const rows = await Promise.all(
        symbols.map((s) =>
          marketChart(s, range).then(
            (chart): [string, ChartState] => [s, { chart }],
            (e): [string, ChartState] => [s, { error: failure(e) }],
          ),
        ),
      );
      if (live) set({ key, data: Object.fromEntries(rows) });
    };
    void load();
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, range === "1D" ? 60000 : 300000);
    return () => {
      live = false;
      clearInterval(timer);
    };
    // The key covers the symbols and range.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  const current = state.key === key;
  return {
    loading: symbols.length > 0 && !current,
    data: current ? state.data : {},
    retry: () => {
      set({ key: "", data: {} });
      retry((n) => n + 1);
    },
  };
}
