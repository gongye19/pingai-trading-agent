import { useText } from "./language";
import { Plus, Search } from "lucide-react";

export function ListTools({
  view,
  query,
  search,
  create,
}: {
  view: "signals" | "experiments" | "strategies";
  query: string;
  search: (s: string) => void;
  create: () => void;
}) {
  const tr = useText();
  const label =
    view === "signals"
      ? tr("Search signals", "搜索信号")
      : view === "experiments"
        ? tr("Search experiments", "搜索实验")
        : tr("Search strategies", "搜索策略");
  return (
    <div className="list-tools">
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
      <button className="primary" data-create={view} onClick={create}>
        <Plus />
        {view === "signals" ? tr("New signal", "新建信号") : tr("New experiment", "新建实验")}
      </button>
    </div>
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
