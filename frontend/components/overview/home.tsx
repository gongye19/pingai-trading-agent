import { shownWatchlist } from "../../lib/api/market";
import type { WorkEvent, WorkItem } from "../../lib/api/operations";
import { research } from "../../lib/api/research";
import { useState } from "react";
import type { Studio } from "../../lib/local/studio";
import { HomeSignals } from "./home-signals";
import { HomeStrategies } from "./home-strategies";
import { useText } from "../shared/language";
import { MarketUpdates } from "./market-updates";
import { useOps } from "../operations/operations";
import { useCharts } from "./use-market";
import { Watchlist } from "./watchlist";
import "./overview.css";

// Overview: watchlist, market updates, strategies and signals, from this account only.
export function HomeOverview({
  data,
  go,
  openServer,
  save,
  ask,
  analyze,
}: {
  data: Studio;
  go: (to: string) => void;
  openServer: (kind: string, id: string, eventId?: number) => void;
  save: (update: (current: Studio) => Pick<Studio, "watchlist" | "watchSymbol">) => void;
  analyze: (symbol: string, question: string) => void;
  ask: (question: string) => void;
}) {
  const tr = useText(),
    ops = useOps();
  const symbols = shownWatchlist(
    data.watchlist,
    [
      ...ops.items
        .filter((i) => i.kind === "strategy" || i.kind === "alert")
        .map((i) => i.spec.symbol),
      ...((ops.publicSite || ops.researchOnly) ? ["BTC", "ETH", "SOL", "AVAX", "NVDA", "AAPL", "GOOGL", "SPY"] : []),
      ...data.trials.map((t) => t.remote?.plan.symbol ?? t.rule?.symbol),
    ],
    ops.loading,
  );
  const [preview, previewAsset] = useState<string>();
  const symbol = preview ?? (data.watchSymbol && symbols.includes(data.watchSymbol) ? data.watchSymbol : symbols[0]);
  const daily = useCharts(symbols, "1D");
  const initializing = data.watchlist === undefined && ops.loading;
  const choose = (watchSymbol: string) => {
    if (!symbols.includes(watchSymbol)) return previewAsset(watchSymbol);
    previewAsset(undefined);
    save(() => ({ watchSymbol }));
  };
  const [failed, fail] = useState(false);
  async function openEvent(e: WorkEvent, item?: WorkItem) {
    fail(false);
    if (e.unread) {
      try {
        await research("read", "POST", { id: e.id });
        await ops.refresh();
      } catch {
        fail(true);
        return;
      }
    }
    if (item) openServer(e.kind, e.ref, e.id);
  }
  return (
    <>
      {failed && (
        <p role="alert">{tr("Could not mark as read. Try again.", "标记已读失败，请重试。")}</p>
      )}
      {(ops.offline || !ops.enabled) && (
        <div role="alert" className="overview-offline">
          {tr(
            "Workspace offline. Server data may be outdated.",
            "工作区离线，服务端数据可能已过期。",
          )}{" "}
          {ops.enabled && (
            <button className="subtle" onClick={() => void ops.refresh()}>
              {tr("Retry", "重试")}
            </button>
          )}
        </div>
      )}
      <div className="dashboard home-grid">
        <Watchlist
          daily={daily}
          initializing={initializing}
          symbols={symbols}
          symbol={symbol}
          select={choose}
          save={(change) => {
            save((prev) => {
              const watchlist = change(prev.watchlist ?? symbols);
              return { watchlist, watchSymbol: preview && watchlist.includes(preview) ? preview : prev.watchSymbol };
            });
            if (preview && change(symbols).includes(preview)) previewAsset(undefined);
          }}
          ask={ask}
        />
        <MarketUpdates
          symbol={symbol}
          analyze={analyze}
          daily={daily}
          initializing={initializing}
          symbols={symbols}
          select={choose}
          ask={ask}
        />
      </div>
      <div className="dashboard home-bottom">
        <HomeStrategies trials={data.trials} open={(x) => openServer(x.kind, x.id)} go={go} />
        <HomeSignals open={openEvent} openMonitor={id => openServer("alert", id)} viewAll={() => go("signals")} />
      </div>
    </>
  );
}
