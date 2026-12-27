import { NotebookBadge } from "../knowledge/notebook-badge";
import { ArrowLeft, Menu } from "lucide-react";
import type { ReactNode } from "react";

import { useText } from "../shared/language";
import { ListTools } from "../shared/studio-ui";

export function Topbar({
  view,
  title,
  back,
  query,
  search,
  go,
  openMenu,
  bell,
}: {
  view: string;
  title: string;
  // Detail pages show a path back to the board or experiment list instead of a title.
  back?: "experiments" | "strategies";
  query: string;
  search: (q: string) => void;
  go: (to: string) => void;
  openMenu: () => void;
  bell: ReactNode;
}) {
  const tr = useText();
  return (
    <header className="topbar">
      <div className="title-group">
        <button className="icon-btn mobile" onClick={openMenu} aria-label={tr("Open menu")}>
          <Menu />
        </button>

        {back ? (
          <button className="subtle" onClick={() => go(back)}>
            <ArrowLeft /> {back === "experiments" ? tr("Strategy backtests") : tr("Strategies")}
          </button>
        ) : (
          <h1>
            {title}
            {view === "notebook" && <NotebookBadge />}
          </h1>
        )}
      </div>
      <div className="top-actions">
        {(view === "signals" ||
          view === "tracking" ||
          view === "ideas" ||
          view === "experiments" ||
          view === "strategies") && <ListTools view={view} query={query} search={search} />}
        {bell}
      </div>
    </header>
  );
}
