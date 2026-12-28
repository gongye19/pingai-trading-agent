import { NotebookBadge } from "../knowledge/notebook-badge";
import { ArrowLeft, BookOpen, Menu } from "lucide-react";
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
  guide,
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
  guide: (question: string) => void;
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
        {view === "overview" && (
          <button
            className="secondary"
            type="button"
            data-start-guide=""
            onClick={() =>
              guide(
                tr(
                  "I’m new to PingAI. What can I do here, how do the main features work, and what’s a good first step?",
                  "我是第一次用 PingAI。这里能做什么？请介绍主要功能和用法，再告诉我第一步可以怎么做。",
                ),
              )
            }
          >
            <BookOpen />
            {tr("Getting started", "新手指南")}
          </button>
        )}
        {bell}
      </div>
    </header>
  );
}
