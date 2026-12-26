import { useText } from "./language";
import {
  Activity,
  Wallet,
  BookOpen,
  ChartNoAxesCombined,
  Ellipsis,
  Settings,
  History,
  ArrowLeft,
  Cable,
  Bell,
  Home,
  UserRound,
  Check,
  ChevronRight,
  LayoutGrid,
  Radio,
  Sparkles,
  X,
} from "lucide-react";
import { useState, useEffect, useRef } from "react";
import type { Preferences, SettingsTab } from "../lib/preferences";
import { Mark } from "./art";

export const nav = [
  ["overview", "Overview", LayoutGrid],
  ["ai", "AI Workspace", Sparkles],
  ["signals", "Signals", Radio],
  ["strategies", "Strategies", ChartNoAxesCombined],
  ["accounts", "Trading accounts", Wallet],
  ["notebook", "Notebook", BookOpen],
  ["activity", "Activity", Activity],
] as const;

export function Avatar({ prefs }: { prefs: Preferences }) {
  return (
    <span
      className="avatar"
      aria-hidden="true"
      style={prefs.avatar ? { backgroundImage: "url(" + prefs.avatar + ")" } : undefined}
    >
      {prefs.avatar ? null : Array.from(prefs.displayName || "D")[0].toUpperCase()}
    </span>
  );
}

export function SideNav({
  settings,
  back,
  account,
  route,
  go,
  prefs,
  change,
  api,
  unread,
  mobile,
  hide,
}: {
  settings?: SettingsTab;
  back: () => void;
  account: (tab: SettingsTab) => void;
  route: string;
  go: (s: string) => void;
  prefs: Preferences;
  change: (next: Preferences) => void;
  api: string;
  unread: number;

  mobile: boolean;
  hide: () => void;
}) {
  const tr = useText();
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
              <button onClick={() => go("overview")}>
                <LayoutGrid />
                {tr("Overview")}
              </button>
              <button onClick={() => go("activity")}>
                <Activity />
                {tr("Activity")}
              </button>
              <hr />
              <div className="settings-group">
                <Settings />
                {tr("Settings")}
              </div>
              {(
                [
                  ["profile", tr("Profile", "个人资料")],
                  ["connections", tr("Connections", "连接管理")],
                  ["workspace", tr("Workspace", "工作区")],
                ] as const
              ).map(([key, title]) => (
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
                  aria-label={tr(name)}
                  onClick={() => go(key)}
                  aria-current={
                    (/^(strategy\/|experiment|deployment\/)/.test(route)
                      ? "strategies"
                      : route.split("/")[0]) === key
                      ? "page"
                      : undefined
                  }
                >
                  <Icon />
                  {tr(name)}
                  {key === "signals" && unread > 0 && <span className="inbox-count">{unread}</span>}
                </button>
              ))}
            </nav>
          </>
        )}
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
                <button data-user="profile" onClick={() => openTab("profile")}>
                  <b>{prefs.displayName || tr("Demo user", "演示用户")}</b>
                  <small>{tr("Personal workspace", "个人工作区")}</small>
                </button>
                <button
                  data-user="settings"
                  className="icon-btn"
                  aria-label={tr("Settings")}
                  onClick={() => openTab("profile")}
                >
                  <Settings />
                </button>
              </div>
              <button className="user-row" onClick={() => openTab("profile")}>
                {tr("Profile", "个人资料")}
                <UserRound />
              </button>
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
              <button
                className="user-row"
                onClick={() => {
                  dismiss();
                  go("overview");
                }}
              >
                {tr("Home Page", "首页")}
                <Home />
              </button>
              <button
                className="user-row"
                onClick={() => {
                  dismiss();
                  go("activity");
                }}
              >
                {tr("Activity")}
                <History />
              </button>
              <button className="user-row" onClick={() => openTab("connections")}>
                {tr("Connections", "连接管理")}
                <Cable />
              </button>
              <button className="primary user-settings" onClick={() => openTab("profile")}>
                {tr("Account Settings", "账户设置")}
              </button>
              <button className="user-state" onClick={() => openTab("workspace")}>
                <span>{tr("API status", "API 状态")}</span>
                <small>
                  {api === "ready"
                    ? tr("Connected · Testnet", "已连接 · 测试网")
                    : tr("Offline", "离线")}
                </small>
                <i data-ready={api === "ready"} />
              </button>
            </div>
          )}
          <div className="user-dock">
            <button
              className="account-trigger"
              ref={trigger}
              aria-label={tr("Profile and settings", "个人资料与设置")}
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
              <Avatar prefs={prefs} />
              <b>{prefs.displayName || tr("Demo user", "演示用户")}</b>
              <span className="dock-icon">
                <Ellipsis size={14} />
              </span>
            </button>
            {!settings && (
              <button
                className="dock-icon"
                aria-label={tr("Signal updates", "信号消息")}
                title={tr("Signal updates", "信号消息")}
                onClick={() => go("signals")}
              >
                <Bell size={15} />
                {unread > 0 && <i />}
              </button>
            )}
          </div>
        </div>
      </aside>
    </>
  );
}
