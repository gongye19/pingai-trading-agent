import { useText } from "./language";
import {
  Activity,
  Wallet,
  BookOpen,
  ChartNoAxesCombined,
  Ellipsis,
  Settings,
  History,
  UserRound,
  Check,
  ChevronRight,
  LayoutGrid,
  Radio,
  Sparkles,
  X,
} from "lucide-react";
import { useState, useEffect, useRef } from "react";
import type { Preferences } from "../lib/preferences";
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

export function SideNav({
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
  account: (tab: "profile" | "settings") => void;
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
  }, [route]);
  const markets = {
    stocks: tr("US Stocks", "美股"),
    crypto: tr("Digital Assets", "虚拟资产"),
    both: tr("Both markets", "两者都关注"),
  };
  const languages = { en: "English", "zh-CN": "简体中文" };
  const options = { interest: markets, language: languages };
  function openTab(tab: "profile" | "settings") {
    dismiss();
    account(tab);
  }

  return (
    <>
      {mobile && <button aria-label={tr("Close navigation")} className="shade" onClick={hide} />}
      <aside className={"sidebar " + (mobile ? "shown" : "")}>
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
              title={route === "ai" ? tr(name) : undefined}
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
                  <b>{tr("Demo user", "演示用户")}</b>
                  <small>{tr("Personal workspace", "个人工作区")}</small>
                </button>
                <button
                  data-user="settings"
                  className="icon-btn"
                  aria-label={tr("Settings")}
                  onClick={() => openTab("settings")}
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
              <hr />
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
              <button className="user-row" onClick={() => openTab("settings")}>
                {tr("Settings")}
                <Settings />
              </button>
              <div className="user-state">
                <span>{tr("API status", "API 状态")}</span>
                <small>
                  {api === "ready"
                    ? tr("Connected · Testnet", "已连接 · 测试网")
                    : tr("Offline", "离线")}
                </small>
                <i data-ready={api === "ready"} />
              </div>
            </div>
          )}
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
            <span className="avatar">D</span>
            <b>{tr("Demo user", "演示用户")}</b>
            <Ellipsis size={17} />
          </button>
        </div>
      </aside>
    </>
  );
}
