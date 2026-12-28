import { useEffect, useRef, useState } from "react";
import { overviewQuote, quoteInterval, type Chart, type ChartRange } from "../../lib/api/market";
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
      set((prev) => ({
        key, scope,
        data: { ...(prev?.key === key && prev.scope === scope ? prev.data : {}), [symbol]: row },
      }));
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
        delete data[symbol];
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
  const data = state?.key === key && state.scope === scope ? state.data : {};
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
