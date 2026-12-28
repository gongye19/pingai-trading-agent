import { useEffect, useRef, useState } from "react";
import { cachedQuote, overviewQuote, quoteInterval, type Chart, type ChartRange } from "../../lib/api/market";
import { ApiError, workspaceScope } from "../../lib/api/research";

export type ChartState = { chart?: Chart; error?: "unsupported" | "empty" | "unavailable" };

export function failure(error: unknown): ChartState["error"] {
  const status = error instanceof ApiError ? error.status : 0;
  return status === 422 ? "unsupported" : status === 404 ? "empty" : "unavailable";
}

// Charts for each symbol, refreshed while the page is visible. Results for another
// set of symbols or another range are never shown as the current ones.
export function useCharts(symbols: string[], range: ChartRange) {
  const key = symbols.join(",") + "|" + range;
  const scope = workspaceScope();
  const [state, set] = useState<{ key: string; scope: object; data: Record<string, ChartState> }>();
  const reload = useRef<(symbol: string) => void>(undefined);
  useEffect(() => {
    if (!symbols.length) return;
    let live = true;
    // Publish each quote immediately. A slow ticker must not block the other movers.
    const timers = new Map<string, ReturnType<typeof setTimeout>>();
    const active = new Set<string>();
    async function load(symbol: string) {
      if (active.has(symbol) || scope !== workspaceScope()) return;
      active.add(symbol);
      let row: ChartState;
      let delay = quoteInterval(range);
      try {
        const { chart, until } = await overviewQuote(symbol, range);
        row = { chart };
        delay = Math.max(1, until - Date.now());
      } catch (error) {
        row = { error: failure(error) };
      }
      active.delete(symbol);
      if (!live || scope !== workspaceScope()) return;
      set((prev) => {
        const data = prev?.key === key && prev.scope === scope ? prev.data : {};
        const old = data[symbol]?.chart;
        const next = old && row.error === "unavailable"
          ? { ...row, chart: { ...old, stale: true } } : row;
        return { key, scope, data: { ...data, [symbol]: next } };
      });
      timers.set(symbol, setTimeout(() => {
        timers.delete(symbol);
        if (!document.hidden) void load(symbol);
      }, delay));
    }
    function resume() {
      if (document.hidden) return;
      for (const symbol of symbols) {
        if (!timers.has(symbol)) void load(symbol);
      }
    }
    reload.current = (symbol) => {
      if (!symbols.includes(symbol) || scope !== workspaceScope()) return;
      clearTimeout(timers.get(symbol));
      timers.delete(symbol);
      set((prev) => {
        if (prev?.key !== key || prev.scope !== scope) return prev;
        const data = { ...prev.data };
        if (!data[symbol]?.chart) delete data[symbol];
        return { ...prev, data };
      });
      void load(symbol);
    };
    resume();
    document.addEventListener("visibilitychange", resume);
    return () => {
      live = false;
      reload.current = undefined;
      timers.forEach(clearTimeout);
      document.removeEventListener("visibilitychange", resume);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, scope]);
  const data: Record<string, ChartState> = state?.key === key && state.scope === scope ? { ...state.data } : {};
  // A hot switch should never paint an empty chart before the effect resolves.
  for (const symbol of symbols) {
    if (data[symbol]) continue;
    const chart = cachedQuote(symbol, range);
    if (chart) data[symbol] = { chart };
  }
  return {
    loading: symbols.some((symbol) => !data[symbol]),
    data,
    retry: (target?: string) => {
      for (const symbol of target ? [target] : symbols) {
        if (data[symbol]?.error === "unavailable") reload.current?.(symbol);
      }
    },
  };
}

// The two directories settle independently. Hide the previous result immediately
// when switching query, selected ticker or workspace, even before effects run.
export function useMarketRead<T>(key: string, read: (key: string) => Promise<T>, delay = 0) {
  const scope = workspaceScope();
  const [attempt, setAttempt] = useState(0);
  const [result, set] = useState<{ key: string; scope: object; attempt: number; data?: T }>();
  useEffect(() => {
    if (!key) return;
    let current = true;
    const timer = setTimeout(() => {
      if (scope !== workspaceScope()) return;
      const finish = (data?: T) => {
        if (current && scope === workspaceScope()) set({ key, scope, attempt, data });
      };
      read(key).then(finish, () => finish());
    }, delay);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [key, read, delay, attempt, scope]);
  const row = result?.key === key && result.scope === scope && result.attempt === attempt ? result : undefined;
  return {
    data: row?.data,
    loading: !!key && !row,
    failed: !!row && !row.data,
    retry: () => setAttempt(n => n + 1),
  };
}
