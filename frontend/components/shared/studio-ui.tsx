import { useText } from "./language";
import { Search } from "lucide-react";

export function ListTools({
  view,
  query,
  search,
}: {
  view: "signals" | "tracking" | "ideas" | "experiments" | "strategies";
  query: string;
  search: (s: string) => void;
}) {
  const tr = useText();
  const label =
    view === "signals"
      ? tr("Search signals", "搜索信号")
      : view === "tracking"
        ? tr("Search tracked tasks", "搜索跟踪任务")
        : view === "ideas"
          ? tr("Search ideas", "搜索想法")
          : view === "experiments"
            ? tr("Search backtests", "搜索回测")
            : tr("Search strategies", "搜索策略");
  return (
    <label className="lab-search">
      <Search size={16} />
      <input
        type="search"
        aria-label={label}
        placeholder={label + "…"}
        value={query}
        onChange={(e) => search(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            if (query) search("");
            else e.currentTarget.blur();
          }
        }}
      />
      {!query && <kbd>/</kbd>}
    </label>
  );
}

export function Steps({ labels, index }: { labels: string[]; index: number }) {
  const tr = useText();
  return (
    <div className="steps">
      {labels.map((s, i) => (
        <span
          key={s}
          className={i <= index ? "reached" : ""}
          aria-current={i === index ? "step" : undefined}
        >
          {tr(s)}
        </span>
      ))}
    </div>
  );
}
