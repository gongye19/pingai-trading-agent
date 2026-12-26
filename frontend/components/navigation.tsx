import { useText } from "./language";
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  Command,
  LayoutGrid,
  FlaskConical,
  Radio,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { Mark } from "./art";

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
  route,
  go,
  open,
  mobile,
  hide,
}: {
  route: string;
  go: (s: string) => void;
  open: (s: string) => void;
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
      </aside>
    </>
  );
}
