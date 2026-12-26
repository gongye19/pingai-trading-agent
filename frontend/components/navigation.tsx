import { useText } from "./language";
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  SquarePen,
  MessageSquare,
  LayoutGrid,
  ChevronsUpDown,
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
  ["strategies", "Strategies", ChartNoAxesCombined],
  ["notebook", "Notebook", BookOpen],
  ["activity", "Activity", Activity],
] as const;

export function SideNav({
  account,
  route,
  go,
  sessions,
  active,
  choose,
  unread,
  mobile,
  hide,
}: {
  account: () => void;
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
                (/^(strategy\/|experiment|deployment\/)/.test(route) ? "strategies" : route) === key
                  ? "page"
                  : undefined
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
        <div className="sidebar-account">
          <button
            className="account-trigger"
            aria-label={tr("Profile and settings", "个人资料与设置")}
            aria-haspopup="dialog"
            onClick={account}
          >
            <span className="avatar">D</span>
            <span className="user-copy">
              <b>{tr("Demo user", "演示用户")}</b>
              <small>{tr("Personal workspace", "个人工作区")}</small>
            </span>
            <ChevronsUpDown size={15} />
          </button>
        </div>
      </aside>
    </>
  );
}
