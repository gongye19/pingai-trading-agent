import { useState } from "react";
import { Bitcoin, ChartCandlestick, Check, Globe2, Layers3 } from "lucide-react";
import type { Preferences } from "../lib/preferences";
import { Sheet } from "./panels";
import { useText } from "./language";

export function Profile({
  value,
  save,
  close,
}: {
  value: Preferences;
  save: (next: Preferences) => void;
  close: () => void;
}) {
  const [draft, set] = useState(value);
  const tr = useText();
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
    <Sheet title={tr("Profile & preferences", "个人资料与偏好")} close={close} center>
      <form
        className="sheet-body preferences"
        onSubmit={(e) => {
          e.preventDefault();
          save(draft);
        }}
      >
        <div className="entity">
          <span className="avatar">D</span>
          <span>
            <b>{tr("Demo user", "演示用户")}</b>
            <small>{tr("Personal workspace", "个人工作区")}</small>
          </span>
        </div>
        <fieldset>
          <legend>{tr("Markets to follow", "关注市场")}</legend>
          <p>
            {tr(
              "Personalize your overview, daily brief and market updates. Your saved work stays available across markets.",
              "选择首页展示的行情、每日简报和市场资讯。其他页面仍可查看所有市场的记录。",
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
            onChange={(e) => set({ ...draft, language: e.target.value as Preferences["language"] })}
          >
            <option value="en" lang="en">
              English
            </option>
            <option value="zh-CN" lang="zh-CN">
              简体中文
            </option>
          </select>
        </label>
        <div className="actions">
          <button className="secondary" type="button" onClick={close}>
            {tr("Cancel", "取消")}
          </button>
          <button className="primary">{tr("Save preferences", "保存偏好")}</button>
        </div>
      </form>
    </Sheet>
  );
}
