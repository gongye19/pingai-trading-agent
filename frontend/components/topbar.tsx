import { ArrowLeft, Bell, Columns3, FlaskConical, ListChecks, Menu, PanelLeft } from "lucide-react";
import type { ReactNode } from "react";
import type { SignalTab } from "../lib/operations";
import { useText } from "./language";
import { ListTools } from "./studio-ui";

export function Topbar({
  view,
  title,
  back,
  signalTab,
  changeTab,
  query,
  search,
  go,
  toggleSidebar,
  openMenu,
  bell,
}: {
  view: string;
  title: string;
  // Detail pages show a path back to the board or experiment list instead of a title.
  back?: "experiments" | "strategies";
  signalTab: SignalTab;
  changeTab: (tab: SignalTab) => void;
  query: string;
  search: (q: string) => void;
  go: (to: string) => void;
  toggleSidebar: () => void;
  openMenu: () => void;
  bell: ReactNode;
}) {
  const tr = useText();
  const inStudio = view === "strategies" || view === "experiments";
  return (
    <header className="topbar">
      <div className="title-group">
        <button className="icon-btn desktop" onClick={toggleSidebar} aria-label={tr("Toggle sidebar")}>
          <PanelLeft />
        </button>
        <button className="icon-btn mobile" onClick={openMenu} aria-label={tr("Open menu")}>
          <Menu />
        </button>
        <span className="divider" />
        {back ? (
          <button className="subtle" onClick={() => go(back)}>
            <ArrowLeft /> {tr("Strategies")} /{" "}
            {back === "experiments" ? tr("Experiments") : tr("Board", "看板")}
          </button>
        ) : (
          <h1>{title}</h1>
        )}
        {view === "signals" && (
          <div className="studio-tabs" role="group" aria-label={tr("Signal types", "信号类型")}>
            {(["tasks", "alerts"] as const).map((key) => (
              <button
                key={key}
                data-tab={key}
                aria-pressed={signalTab === key}
                onClick={() => {
                  if (key !== signalTab) changeTab(key);
                }}
              >
                {key === "tasks" ? <ListChecks /> : <Bell />}
                {key === "tasks" ? tr("Tasks", "任务") : tr("Alerts", "价格提醒")}
              </button>
            ))}
          </div>
        )}
        {inStudio && (
          <div className="studio-tabs" role="group" aria-label={tr("Strategy views", "策略视图")}>
            <button
              data-tab="experiments"
              aria-pressed={view === "experiments"}
              onClick={() => go("experiments")}
            >
              <FlaskConical />
              {tr("Experiments")}
            </button>
            <button
              data-tab="strategies"
              aria-pressed={view === "strategies"}
              onClick={() => go("strategies")}
            >
              <Columns3 />
              {tr("Board", "看板")}
            </button>
          </div>
        )}
      </div>
      <div className="top-actions">
        {(view === "signals" ||
          view === "tracking" ||
          view === "experiments" ||
          view === "strategies") && (
          <ListTools view={view} query={query} search={search} />
        )}
        {bell}
      </div>
    </header>
  );
}
