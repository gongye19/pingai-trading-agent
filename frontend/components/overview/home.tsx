import { shownWatchlist } from "../../lib/api/market";
import type { WorkEvent, WorkItem } from "../../lib/api/operations";
import { research } from "../../lib/api/research";
import { publishedStrategy } from "../../lib/strategies/strategy-board";
import type { Studio } from "../../lib/local/studio";
import { HomeSignals } from "./home-signals";
import { HomeStrategies } from "./home-strategies";
import { useText } from "../shared/language";
import { MarketUpdates } from "./market-updates";
import { useOps } from "../operations/operations";
import { Watchlist } from "./watchlist";
import "./overview.css";

// Overview: watchlist, market updates, strategies and signals, from this account only.
export function HomeOverview({
  data,
  go,
  openServer,
  save,
  ask,
}: {
  data: Studio;
  go: (to: string) => void;
  openServer: (kind: string, id: string) => void;
  save: (update: (current: Studio) => Pick<Studio, "watchlist" | "watchSymbol">) => void;
  ask: (question: string) => void;
}) {
  const tr = useText(),
    ops = useOps();
  const symbols = shownWatchlist(data.watchlist, [
    ...ops.items.filter((i) => i.kind === "strategy" || i.kind === "alert").map((i) => i.spec.symbol),
    ...data.trials.map((t) => t.remote?.plan.symbol ?? t.rule?.symbol),
  ], ops.loading);
  const initializing = data.watchlist === undefined && ops.loading;
  const choose = (watchSymbol: string) => save(() => ({ watchSymbol }));
  function openEvent(e: WorkEvent, item?: WorkItem) {
    if (e.unread) void research("read", "POST", { id: e.id }).then(ops.refresh, () => {});
    if (item && (item.kind === "strategy" ? publishedStrategy(item) : item.state !== "draft"))
      openServer(e.kind, e.ref);
    else if (e.kind === "experiment" && data.trials.some((t) => t.id === e.ref))
      go("experiment/" + e.ref);
    else go("activity");
  }
  return (
    <>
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
          initializing={initializing}
          symbols={symbols}
          choice={data.watchSymbol}
          select={choose}
          save={(change) => save((prev) => ({ watchlist: change(prev.watchlist ?? symbols) }))}
          ask={ask}
        />
        <MarketUpdates initializing={initializing} symbols={symbols} select={choose} ask={ask} />
      </div>
      <div className="dashboard home-bottom">
        <HomeStrategies open={(x) => openServer(x.kind, x.id)} viewAll={() => go("strategies")} />
        <HomeSignals open={openEvent} />
      </div>
    </>
  );
}
