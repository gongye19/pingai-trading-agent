import { LocalAccount } from "./memory";
import { useState, useEffect, type ReactNode } from "react";
import { Bitcoin, ChartCandlestick, Check, Globe2, Layers3 } from "lucide-react";
import type { Preferences, SettingsTab } from "../lib/preferences";
import { Connections } from "./accounts";
import { useText } from "./language";

type Props = {
  bell: ReactNode;
  tab: SettingsTab;

  value: Preferences;
  save: (next: Preferences) => void;

  storageError: boolean;
};

function Card({
  title,
  children,
  hint,
  changed,
  submit,
}: {
  title: string;
  children: ReactNode;
  hint: string;
  changed?: boolean;
  submit?: () => void;
}) {
  const tr = useText();
  return (
    <form
      className="setting-card"
      onSubmit={(e) => {
        e.preventDefault();
        if (changed) submit?.();
      }}
    >
      <div className="setting-body">
        <h2>{title}</h2>
        {children}
      </div>
      <footer>
        <span>{hint}</span>
        {submit && (
          <button type="submit" className="primary" disabled={!changed}>
            {tr("Save", "保存")}
          </button>
        )}
      </footer>
    </form>
  );
}

function Profile({ value, save }: Pick<Props, "value" | "save">) {
  const tr = useText();
  const [draft, set] = useState(value);
  useEffect(() => {
    set((prev) => ({ ...prev, interest: value.interest, language: value.language }));
  }, [value.language, value.interest]);
  const options = [
    ["stocks", ChartCandlestick, tr("US Stocks", "美股"), "NVDA · AAPL · GOOGL"],
    ["crypto", Bitcoin, tr("Digital Assets", "虚拟资产"), "BTC · ETH · SOL"],
    [
      "both",
      Layers3,
      tr("Both markets", "两者都关注"),
      tr("US stocks and digital assets", "美股和虚拟资产"),
    ],
  ] as const;

  return (
    <>
      <Card
        title={tr("Preferences", "使用偏好")}
        hint={tr("Market filters apply to Overview only.", "关注市场仅影响首页。")}
        changed={draft.interest !== value.interest || draft.language !== value.language}
        submit={() => save({ ...value, interest: draft.interest, language: draft.language })}
      >
        <div className="preferences">
          <fieldset>
            <legend>{tr("Markets to follow", "关注市场")}</legend>
            <p>
              {tr(
                "Personalize your watchlist and market updates. Your saved work stays available across markets.",
                "选择首页展示的行情和市场资讯。其他页面仍可查看所有市场的记录。",
              )}
            </p>
            {options.map(([key, Icon, title, description]) => (
              <label key={key} className="preference-row">
                <input
                  type="radio"
                  name="interest"
                  value={key}
                  checked={draft.interest === key}
                  onChange={() => set({ ...draft, interest: key })}
                />
                <Icon size={19} />
                <span>
                  {title}
                  <small>{description}</small>
                </span>
                <span className="radio-check">{draft.interest === key && <Check size={13} />}</span>
              </label>
            ))}
          </fieldset>
          <label className="language-field">
            <span>
              <Globe2 size={17} />
              {tr("Language", "界面语言")}
            </span>
            <select
              value={draft.language}
              onChange={(e) =>
                set({ ...draft, language: e.target.value as Preferences["language"] })
              }
            >
              <option value="en" lang="en">
                English
              </option>
              <option value="zh-CN" lang="zh-CN">
                简体中文
              </option>
            </select>
          </label>
        </div>
      </Card>
    </>
  );
}

export function Account({ bell, tab, value, save, storageError }: Props) {
  const tr = useText();
  return (
    <section className="settings-page">
      <header>
        <h1>{tr("Settings")}</h1>
        <div className="settings-notices">{bell}</div>
      </header>
      <div className="settings-cards">
        {storageError && (
          <div role="alert">
            {tr("Local storage unavailable. Changes will not persist after refresh.")}
          </div>
        )}
        {tab === "connections" ? (
          <Connections />
        ) : (
          <>
            <Profile value={value} save={save} />
            <LocalAccount />
          </>
        )}
      </div>
    </section>
  );
}
