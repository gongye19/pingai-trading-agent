import type { Asset, Period } from "./demo";
import type { Preferences } from "./preferences";

const pages = {
  overview: /^(overview|home|首页|概览|自选|watchlist)$/i,
  ai: /^(ai( workspace)?|AI\s*工作区|会话|sessions?)$/i,
  signals: /^(signals?|信号|研究任务)$/i,
  experiments: /^(experiments?|实验|实验室)$/i,
  strategies: /^(strategies|策略|策略看板)$/i,
  notebook: /^(notebook|笔记本|笔记)$/i,
  activity: /^(activity|notifications?|动态|通知|操作记录|活动记录|活动)$/i,
};
export type Page = keyof typeof pages;
export type Command =
  | { kind: "navigate"; page: Page }
  | { kind: "profile"; field?: "settings" | Preferences["language"] | Preferences["interest"] }
  | { kind: "note" | "signals" | "experiments"; body: string }
  | { kind: "chart"; symbol: Asset; range?: Period }
  | { kind: "watch"; symbol: Asset; follow: boolean }
  | { kind: "experiment"; symbol: Asset }
  | { kind: "strategy"; symbol: Asset; active?: boolean };

// Only a direct message to the floating controller can become a UI command.
// Never accept selectors, scripts or a raw tool name from a message.
export function parseCommand(input: string, symbol?: Asset): Command | undefined {
  const q = input
    .trim()
    .replace(/^(请|帮我|请帮我|please\s+)\s*/i, "")
    .replace(/^帮我/, "")
    .trim();
  if (!q || /(?:sk-[\w-]{10,}|0x[\da-f]{40,}|private key|api[ _-]?key|私钥|助记词)/i.test(q)) return;
  const draft =
    /^(新建笔记|记笔记|记录笔记|保存笔记|写笔记|(?:new |save |add )?note|回测|实验|新建实验|backtest|experiment|创建信号|新建信号|信号|研究任务|(?:new |create )?signal)(?:\s*[:：]\s*|\s+|(?=[\u4e00-\u9fa5]))(.+)$/is.exec(
      q,
    );
  if (draft && draft[2].trim())
    return {
      kind: /笔记|note/i.test(draft[1])
        ? "note"
        : /信号|研究|signal/i.test(draft[1])
          ? "signals"
          : "experiments",
      body: draft[2].trim(),
    };
  if (
    /^(不要|别|取消(?!关注)|don't|do not|never)|下单|交易|买入|卖出|删除|\b(buy|sell|delete|trade)\b/i.test(
      q,
    )
  )
    return;
  const target = q
    .replace(/^(打开|去|查看|看一下|看看|显示|切换到|返回|open |go to |show |view )\s*/i, "")
    .replace(/[。！.!]$/, "")
    .trim();
  for (const page of Object.keys(pages) as Page[])
    if (pages[page].test(target)) return { kind: "navigate", page };
  if (/^(settings|设置|系统设置)$/i.test(target)) return { kind: "profile", field: "settings" };
  if (/^(profile|个人资料|用户设置)$/i.test(target)) return { kind: "profile" };
  const choice = target.replace(
    /^(切换语言到|切换到|切换为|换成|只看|关注|switch to |set language to )\s*/i,
    "",
  );
  if (
    /^(中文|简体中文|chinese|英文|英语|english|美股|us stocks|虚拟资产|数字资产|crypto|both|两个都关注)$/i.test(
      choice,
    )
  ) {
    const field = /英文|英语|english/i.test(choice)
      ? "en"
      : /中文|chinese/i.test(choice)
        ? "zh-CN"
        : /美股|stocks/i.test(choice)
          ? "stocks"
          : /资产|crypto/i.test(choice)
            ? "crypto"
            : "both";
    return { kind: "profile", field };
  }
  if (!symbol) return;
  if (/实验|experiment/i.test(q)) return { kind: "experiment", symbol };
  if (/策略|strategy/i.test(q)) {
    const pause = /暂停|pause/i.test(q),
      resume = /恢复|resume/i.test(q);
    if (pause && resume) return;
    return { kind: "strategy", symbol, active: pause ? false : resume ? true : undefined };
  }
  if (
    /自选|watchlist|关注|follow/i.test(q) &&
    /移除|加入|添加|关注|取消关注|从自选删除|\b(add|remove|follow|unfollow)\b/i.test(q)
  )
    return { kind: "watch", symbol, follow: !/移除|remove|unfollow|取消关注/i.test(q) };
  const period = /(\d+)\s*(?:天|日|d(?:ays?)?\b)/i.exec(q);
  if (period && !["1", "7", "30", "90"].includes(period[1])) return;
  if (
    /查看|看看|打开|看一下|走势|行情|图表|曲线|chart|show|view|open|价格|price/i.test(q) ||
    target.toUpperCase() === symbol
  )
    return { kind: "chart", symbol, range: period ? ((period[1] + "D") as Period) : undefined };
}

// A workspace chat can suggest an internal destination, never execute a page command.
export function workspacePage(text: string) {
  const target = text
    .trim()
    .replace(
      /^(请|帮我|请帮我|please )?\s*(打开|去|查看|看看|看一下|显示|切换到|返回|open |go to |show |view )\s*(我的|my )?/i,
      "",
    )
    .replace(/[。！.!]$/, "")
    .trim();
  if (
    /^(?:交易账户|账户|持仓|订单|hyperliquid(?:\s*账户)?|trading accounts?|positions|orders)$/i.test(
      target,
    )
  )
    return "accounts";
  if (/^(?:market updates|市场资讯)$/i.test(target)) return "overview";
  return (Object.keys(pages) as Page[]).find((k) => k !== "ai" && pages[k].test(target));
}
