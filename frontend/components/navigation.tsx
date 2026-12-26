import {
  Activity,
  BookOpen,
  Bitcoin,
  ChartCandlestick,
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
import { markets, marketUrl, type Market, assets, type Data, type Asset } from "../lib/demo";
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
  data: Data;
  route: string;
  go: (s: string) => void;
  open: (s: string) => void;
  asset: (a: Asset) => void;
  mobile: boolean;
  hide: () => void;
}) {
  return (
    <>
      {mobile && <button aria-label="Close navigation" className="shade" onClick={hide} />}
      <aside className={"sidebar " + (mobile ? "shown" : "")}>
        <div className="brand-row">
          <button className="brand" onClick={() => go("overview")}>
            <Mark />
            PingAI
          </button>
          <button className="icon-btn mobile" onClick={hide} aria-label="Close menu">
            <X />
          </button>
        </div>
        <button className="search" onClick={() => open("search")}>
          <Search />
          Search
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
              {name}
            </button>
          ))}
        </nav>
        <div className="watch">
          <div className="line">
            <span className="eyebrow">Watchlist</span>
            <button className="icon-btn" aria-label="Edit watchlist" onClick={() => open("watch")}>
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
          {!data.watch.length && <button onClick={() => open("watch")}>Add an asset</button>}
        </div>
        <div className="sidebar-end">
          <button className="setting" onClick={() => open("settings")}>
            <Settings2 />
            Settings
          </button>
          <button className="profile" onClick={() => open("settings")}>
            <span className="avatar">D</span>
            <span>
              <b>Demo user</b>
              <small>Personal workspace</small>
            </span>
            <ChevronsUpDown size={16} />
          </button>
        </div>
      </aside>
    </>
  );
}

export function MarketSwitch({ market, route }: { market: Market; route: string }) {
  const next = route.startsWith("strategy/") ? "strategies" : route;
  return (
    <div className="market-switch" role="group" aria-label="Market">
      {(["stocks", "crypto"] as const).map((key) => {
        const Icon = key === "stocks" ? ChartCandlestick : Bitcoin;
        return (
          <a
            key={key}
            href={marketUrl(key, key === market ? route : next)}
            aria-current={key === market ? "page" : undefined}
          >
            <Icon size={16} />
            {markets[key].title}
          </a>
        );
      })}
    </div>
  );
}
