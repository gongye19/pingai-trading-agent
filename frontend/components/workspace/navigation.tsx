import { isExperimentRoute } from "../../lib/workspace/route-view";
import { NotebookBadge } from "../knowledge/notebook-badge";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import {
  House,
  FlaskConical,
  PanelLeftClose,
  PanelLeftOpen,
  Wallet,
  UserRound,
  BookOpen,
  ChartNoAxesCombined,
  Ellipsis,
  Settings,
  ArrowLeft,
  Check,
  ChevronRight,
  Crosshair,
  LayoutGrid,
  Radio,
  Sparkles,
  X,
} from "lucide-react";
import { IdentityContext } from "../knowledge/memory";
import { useContext, useState, useEffect, useRef } from "react";
import type { Preferences, SettingsTab } from "../../lib/workspace/preferences";
import { Mark, Wordmark } from "../shared/art";

export const nav = [
  ["overview", "Overview", LayoutGrid],
  ["ai", "AI Workspace", Sparkles],
  ["signals", "Signals", Radio],
  ["tracking", "Tracking", Crosshair],
  ["experiments", "Experiments", FlaskConical],
  ["strategies", "Strategies", ChartNoAxesCombined],
  ["accounts", "Trading accounts", Wallet],
  ["notebook", "Notebook", BookOpen],
] as const;

export function Avatar({ prefs }: { prefs: Pick<Preferences, "avatar" | "displayName"> }) {
  return (
    <span
      className="avatar"
      aria-hidden="true"
      style={prefs.avatar ? { backgroundImage: "url(" + prefs.avatar + ")" } : undefined}
    >
      {prefs.avatar ? null : prefs.displayName ? (
        Array.from(prefs.displayName)[0].toUpperCase()
      ) : (
        <UserRound size="55%" />
      )}
    </span>
  );
}

export function SideNav({
  settings,
  collapsed,
  toggle,
  back,
  account,
  route,
  go,
  prefs,
  change,
  unread,
  mobile,
  hide,
}: {
  settings?: SettingsTab;
  collapsed: boolean;
  toggle: () => void;
  back: () => void;
  account: (tab: SettingsTab) => void;
  route: string;
  go: (s: string) => void;
  prefs: Preferences;
  change: (next: Preferences) => void;
  unread: { signals: number; tracking: number };

  mobile: boolean;
  hide: () => void;
}) {
  const tr = useText();
  const { username, publicSite } = useContext(IdentityContext);
  const { researchOnly } = useOps();
  const preferencesLabel = researchOnly
    ? tr("Preferences", "使用偏好")
    : tr("Preferences and connections", "偏好与连接");
  const pages = nav.filter(([key]) => !researchOnly || (key !== "accounts" && key !== "tracking"));
  const accountName = researchOnly
    ? tr("Guest workspace", "访客工作区")
    : prefs.displayName ||
      username ||
      (publicSite ? tr("Guest workspace", "访客工作区") : tr("My account", "我的账户"));
  const [pop, show] = useState<"main" | "interest" | "language">();
  const area = useRef<HTMLDivElement>(null),
    trigger = useRef<HTMLButtonElement>(null);
  function dismiss() {
    show(undefined);
    trigger.current?.focus({ preventScroll: true });
  }
  useEffect(() => {
    if (!pop) return;
    function out(e: Event) {
      if (!area.current?.contains(e.target as Node)) show(undefined);
    }
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") dismiss();
    }
    document.addEventListener("pointerdown", out);
    document.addEventListener("focusin", out);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", out);
      document.removeEventListener("focusin", out);
      document.removeEventListener("keydown", key);
    };
  }, [pop]);
  useEffect(() => {
    show(undefined);
  }, [route, settings]);
  const markets = {
    stocks: tr("US Stocks", "美股"),
    crypto: tr("Digital Assets", "虚拟资产"),
    both: tr("Both markets", "两者都关注"),
  };
  const languages = { en: "English", "zh-CN": "简体中文" };
  const options = { interest: markets, language: languages };
  function openTab(tab: SettingsTab) {
    dismiss();
    account(tab);
  }

  return (
    <>
      {mobile && <button aria-label={tr("Close navigation")} className="shade" onClick={hide} />}
      <aside className={"sidebar " + (mobile ? "shown" : "")}>
        {settings ? (
          <>
            <button className="settings-back" onClick={back}>
              <ArrowLeft size={19} />
              {tr("Back", "返回")}
            </button>
            <nav aria-label={tr("Settings")}>
              <div className="settings-group">
                <Settings />
                {tr("Settings")}
              </div>
              {(
                [
                  ["profile", tr("Preferences", "偏好设置")],
                  ["connections", tr("Connections", "连接管理")],
                ] as const
              )
                .filter(([key]) => !researchOnly || key !== "connections")
                .map(([key, title]) => (
                  <button
                    className="settings-sub"
                    key={key}
                    aria-current={settings === key ? "page" : undefined}
                    onClick={() => account(key)}
                  >
                    {title}
                  </button>
                ))}
            </nav>
          </>
        ) : (
          <>
            <div className="brand-row">
              <button className="brand" aria-label="PingAI" onClick={() => go("overview")}>
                <Mark />
                <Wordmark width={94} />
              </button>
              <button
                type="button"
                className="icon-btn desktop rail-toggle"
                onClick={toggle}
                aria-label={tr("Toggle sidebar")}
                aria-expanded={!collapsed}
                title={
                  collapsed ? tr("Expand sidebar", "展开侧栏") : tr("Collapse sidebar", "折叠侧栏")
                }
              >
                {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
              </button>
              <button className="icon-btn mobile" onClick={hide} aria-label={tr("Close menu")}>
                <X />
              </button>
            </div>
            <nav>
              {pages.map(([key, name, Icon]) => (
                <button
                  key={key}
                  data-page={key}
                  aria-label={
                    key === "notebook" ? tr("Notebook · In development", "笔记 · 开发中") : tr(name)
                  }
                  title={
                    key === "notebook" ? tr("Notebook · In development", "笔记 · 开发中") : tr(name)
                  }
                  onClick={() => go(key)}
                  aria-current={
                    (isExperimentRoute(route)
                      ? "experiments"
                      : /^(strategy|deployment)\//.test(route)
                        ? "strategies"
                        : route.split("/")[0]) === key
                      ? "page"
                      : undefined
                  }
                >
                  <Icon />
                  <span className="nav-label">
                    {tr(name)}
                    {key === "notebook" && <NotebookBadge />}
                  </span>
                  {(key === "signals" || key === "tracking") && unread[key] > 0 && (
                    <span className="inbox-count">{unread[key]}</span>
                  )}
                </button>
              ))}
            </nav>
          </>
        )}
        <button
          type="button"
          className="return-home"
          data-return-home=""
          title={tr("Back to homepage", "返回首页")}
          onClick={() => { location.hash = ""; }}
        >
          <House size={17} />
          <span className="nav-label">{tr("Back to homepage", "返回首页")}</span>
        </button>
        <div className="sidebar-account" ref={area}>
          {pop && (
            <div
              className="user-pop"
              id="user-menu"
              role="group"
              aria-label={tr("Account", "账户")}
              onKeyDown={(e) => {
                if (!["ArrowUp", "ArrowDown"].includes(e.key)) return;
                e.preventDefault();
                const items = Array.from(e.currentTarget.querySelectorAll("button"));
                items[
                  (items.indexOf(document.activeElement as HTMLButtonElement) +
                    (e.key === "ArrowDown" ? 1 : -1) +
                    items.length) %
                    items.length
                ]?.focus();
              }}
            >
              <div className="user-id">
                {/* One entry point: settings open on the profile tab. */}
                <button data-user="profile" onClick={() => openTab("profile")}>
                  <b>{accountName}</b>
                  <small>{preferencesLabel}</small>
                </button>
              </div>
              {(["interest", "language"] as const).map((key) => (
                <div key={key}>
                  <button
                    className="user-row"
                    aria-expanded={pop === key}
                    onClick={() => show(pop === key ? "main" : key)}
                  >
                    {key === "interest" ? tr("Markets", "关注市场") : tr("Language", "语言")}
                    <small>
                      {key === "interest" ? markets[prefs.interest] : languages[prefs.language]}
                    </small>
                    <ChevronRight />
                  </button>
                  {pop === key && (
                    <div className="user-options">
                      {Object.entries(options[key]).map(([k, v]) => (
                        <button
                          key={k}
                          className="user-row"
                          aria-pressed={prefs[key] === k}
                          onClick={() => {
                            dismiss();
                            change({ ...prefs, [key]: k });
                          }}
                        >
                          {v}
                          {prefs[key] === k && <Check />}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <div className="user-dock">
            <button
              className="account-trigger"
              ref={trigger}
              aria-label={preferencesLabel}
              aria-expanded={!!pop}
              aria-controls={pop ? "user-menu" : undefined}
              onKeyDown={(e) => {
                if (e.key === "ArrowUp" || e.key === "ArrowDown") {
                  e.preventDefault();
                  show("main");
                  requestAnimationFrame(() =>
                    area.current?.querySelector<HTMLButtonElement>("[data-user=profile]")?.focus(),
                  );
                }
              }}
              onClick={() => show(pop ? undefined : "main")}
            >
              <Avatar prefs={researchOnly ? {} : prefs} />
              <b>{accountName}</b>
              <span className="dock-icon">
                <Ellipsis size={14} />
              </span>
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
