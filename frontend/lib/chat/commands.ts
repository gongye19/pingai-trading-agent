const pages = {
  overview: /^(overview|home|首页|概览|自选|watchlist)$/i,
  ai: /^(ai( workspace)?|AI\s*工作区|会话|sessions?)$/i,
  tracking: /^(tracking|跟踪|跟踪列表)$/i,
  signals: /^(signals?|信号|研究任务)$/i,
  ideas: /^(ideas?|想法|想法实验)$/i,
  experiments: /^(experiments?|实验|实验室|策略回测|回测|(?:strategy )?backtests?)$/i,
  strategies: /^(strategies|策略|策略看板)$/i,
  notebook: /^(notebook|笔记本|笔记)$/i,
  notifications: /^(notifications?|通知)$/i,
};
export type Page = keyof typeof pages;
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

// Offline workspace messages may suggest a page but never prepare or execute a write.
export function offlineReply(question: string, tr: (en: string, zh?: string) => string) {
  return {
    question,
    answer: workspacePage(question)
      ? tr("Open the linked page to review its records.", "可以打开下方页面查看当前记录。")
      : tr("The Agent is offline. No action was taken.", "Agent 离线，未执行任何操作。"),
    evidence: tr("Offline", "离线"),
  };
}
