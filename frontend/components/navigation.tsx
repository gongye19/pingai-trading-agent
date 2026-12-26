import { useText } from "./language";
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  SquarePen,
  MessageSquare,
  LayoutGrid,
  FlaskConical,
  Radio,
  Sparkles,
  X,
} from "lucide-react";
import type { Session } from "../lib/sessions";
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
  sessions,
  active,
  choose,
  unread,
  mobile,
  hide,
}: {
  route: string;
  go: (s: string) => void;
  sessions: Session[];
  active?: string;
  unread: number;
  choose: (id?: string) => void;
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
        <nav>
          {nav.map(([key, name, Icon]) => (
            <button
              key={key}
              data-page={key}
              onClick={() => go(key)}
              aria-current={
                (route.startsWith("strategy/") ? "strategies" : route) === key ? "page" : undefined
              }
            >
              <Icon />
              {tr(name)}
              {key === "activity" && unread > 0 && <span className="inbox-count">{unread}</span>}
            </button>
          ))}
        </nav>
        <div className="session-list">
          <div className="line">
            <h2>{tr("Sessions", "会话")}</h2>
            <button
              className="icon-btn"
              title={tr("New session", "新建会话")}
              aria-label={tr("New session", "新建会话")}
              onClick={() => choose()}
            >
              <SquarePen size={16} />
            </button>
          </div>
          {!sessions.length && (
            <button className="session-link" onClick={() => choose()}>
              <MessageSquare size={15} />
              {tr("Start a conversation", "开始对话")}
            </button>
          )}
          {sessions.map((session) => (
            <button
              key={session.id}
              className="session-link"
              onClick={() => choose(session.id)}
              aria-current={route === "ai" && active === session.id ? "page" : undefined}
              title={session.title}
            >
              <MessageSquare size={15} />
              <span>{session.title}</span>
            </button>
          ))}
        </div>
      </aside>
    </>
  );
}
