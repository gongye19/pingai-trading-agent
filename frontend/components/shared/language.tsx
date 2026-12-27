import zh from "../../lib/workspace/zh.json";
import { createContext, useContext } from "react";
import type { Preferences } from "../../lib/workspace/preferences";
import { eventTime } from "../../lib/workspace/events";

export const Language = createContext<Preferences["language"]>("en");
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// Keep stored values, form options, instrument codes and user content independent of display language.
function chinese(text: string): string {
  if (Object.hasOwn(zh, text)) return zh[text as keyof typeof zh];
  const date = /^(\w{3}) (\d{1,2})(, .*)?$/.exec(text);
  if (date && months.includes(date[1]))
    return months.indexOf(date[1]) + 1 + "月" + date[2] + "日" + (date[3] ?? "");
  const condition = /^([A-Z]+) (drops|rises) ([\d.]+%)(?: vs\. (.+) · (.+))?$/.exec(text);
  if (condition) {
    const [, symbol, move, amount, basis, mode] = condition;
    const ref = basis ? " 相对" + chinese(basis[0].toUpperCase() + basis.slice(1)) : "";
    return (
      symbol +
      ref +
      (move === "drops" ? " 下跌 " : " 上涨 ") +
      amount +
      (mode ? " · " + chinese(mode) : "")
    );
  }
  return text
    .replace(/^(\d+)m ago$/, "$1 分钟前")
    .replace(/^(\d+)h ago$/, "$1 小时前")
    .replace(/^([A-Z]+) buy filled$/, "$1 买入成交")
    .replace(/^([A-Z]+) signal triggered$/, "$1 信号已触发")
    .replace(/^Today · /, "今天 · ")
    .replace(/^Previous run · /, "上次运行 · ");
}
// Event times: ISO stamps render in the reader's zone, older labels are translated text.
export function useTime() {
  const lang = useContext(Language),
    tr = useText();
  return (time: string, clock = false) => eventTime(time, tr, lang, clock);
}
export function useText() {
  const lang = useContext(Language);
  return (en: string, translation?: string) => (lang === "zh-CN" ? (translation ?? chinese(en)) : en);
}
