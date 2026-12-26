import { useText } from "./language";
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  ChevronsUpDown,
  Command,
  LayoutGrid,
  FlaskConical,
  Plus,
  Radio,
  Search,
  Settings2,
  Sparkles,
  X,
} from "lucide-react";
import { assets, type Data, type Asset } from "../lib/demo";
import { Mark, Coin } from "./art";

export const nav = [
  ["overview", "Overview", LayoutGrid],
  ["ai", "AI Workspace", Sparkles],
  ["signals", "Signals", Radio],
  ["experiments", "Experiments", FlaskConical],
  ["strategies", "Strategies", ChartNoAxesCombined],
  ["notebook", "Notebook", BookOpen],
  ["activity", "Activity", Activity],
] as const;

export function SideNav({
  data,
  route,
  go,
  open,
  asset,
  mobile,
  hide,
}: {
  data: Pick<Data, "watch">;
  route: string;
  go: (s: string) => void;
  open: (s: string) => void;
  asset: (a: Asset) => void;
  mobile: boolean;
  hide: () => void;
}) {
  const tr = useText();
  return (
    <>
      {mobile && <button aria-label={tr("Close navigation")} className="shade" onClick={hide} />}
      <aside className={"sidebar " + (mobile ? "shown" : "")}>
        <div className="brand-row">
          <button className="brand" onClick={() => go("overview")}>
            <Mark />
            PingAI
          </button>
          <button className="icon-btn mobile" onClick={hide} aria-label={tr("Close menu")}>
            <X />
          </button>
        </div>
        <button className="search" onClick={() => open("search")}>
          <Search />
          {tr("Search")}{" "}
          <kbd>
            <Command size={11} /> K
          </kbd>
        </button>
        <nav>
          {nav.map(([key, name, Icon]) => (
            <button
              key={key}
              onClick={() => go(key)}
              aria-current={
                (route.startsWith("strategy/") ? "strategies" : route) === key ? "page" : undefined
              }
            >
              <Icon />
              {tr(name)}
            </button>
          ))}
        </nav>
        <div className="watch">
          <div className="line">
            <span className="eyebrow">{tr("Watchlist")}</span>
            <button className="icon-btn" aria-label={tr("Edit watchlist")} onClick={() => open("watch")}>
              <Plus />
            </button>
          </div>
          {data.watch.map((s) => (
            <button key={s} onClick={() => asset(s)}>
              <Coin asset={s} size={21} />
              {s}
              <span className={assets[s].move >= 0 ? "pos" : "neg"}>
                {assets[s].move > 0 ? "+" : ""}
                {assets[s].move.toFixed(2)}%
              </span>
            </button>
          ))}
          {!data.watch.length && <button onClick={() => open("watch")}>{tr("Add an asset")}</button>}
        </div>
        <div className="sidebar-end">
          <button className="setting" onClick={() => open("settings")}>
            <Settings2 />
            {tr("Settings")}
          </button>
          <button className="profile" onClick={() => open("profile")}>
            <span className="avatar">D</span>
            <span>
              <b>{tr("Demo user")}</b>
              <small>{tr("Profile & preferences")}</small>
            </span>
            <ChevronsUpDown size={16} />
          </button>
        </div>
      </aside>
    </>
  );
}
