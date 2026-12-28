import type { Progress, ReplyPhase, StepProgress } from "./sessions";

// Only the latest stream event changes the phase. Earlier text may precede another call.
export function phaseLabel(
  phase: ReplyPhase,
  rows: Progress[],
  tr: (en: string, zh: string) => string,
) {
  switch (phase) {
    case "syncing": return tr("Syncing conversation", "正在同步对话");
    case "waiting": return tr("Waiting for model response", "等待模型响应");
    case "approval": return tr("Waiting for review result", "等待审批结果");
    case "refreshing": return tr("Refreshing review status", "正在更新审批状态");
    case "streaming": return tr("Streaming answer", "正在输出回答");
    case "progress": {
      const active = rows.filter((row) => row.status === "start").length;
      if (!active) return tr("Preparing answer", "正在整理回答");
      return tr(active === 1 ? "Running a tool" : "Running " + active + " tools",
        active === 1 ? "正在调用工具" : "正在调用 " + active + " 个工具");
    }
  }
}

// Legacy stage events describe the same work as the individual tool calls.
export function stepTrail(steps: Progress[]) {
  const calls = steps.filter((s) => "step" in s);
  const rows = calls.length ? calls : steps;
  return { rows, failed: rows.filter((s) => s.status === "failed").length };
}

export function resultCount(step: StepProgress, tr: (en: string, zh: string) => string) {
  const n = step.detail?.count;
  if (n == null || step.status !== "done") return "";
  if (step.action === "read_candles") {
    const requested = step.detail?.bars;
    const count = requested && requested !== n ? n + "/" + requested : String(n);
    return tr(count + (n === 1 && !requested ? " bar" : " bars"), count + " 根");
  }
  if (n === 0 && step.action === "find_hyperliquid_market")
    return tr("No matching market", "未找到匹配的市场");
  if (n === 0 && step.action === "search_tickers")
    return tr("No matching ticker", "未找到匹配的代码");
  if (step.action === "read_news" || step.action === "search_news") {
    if (n === 0) return tr("No matching articles", "未找到相关新闻");
    return tr(n === 1 ? "1 article" : n + " articles", n + " 篇");
  }
  return tr(n === 1 ? "1 result" : n + " results", n + " 条");
}

export function failureLabel(step: StepProgress, tr: (en: string, zh: string) => string) {
  // The same limits also protect approvals and workspace writes.
  const write = /^(start_|send_|prepare_|control_|save_)/.test(step.action);
  switch (step.reason) {
    case "budget":
      return write ? tr("Action limit reached", "本轮操作已达上限")
        : tr("Research limit reached", "本轮查询已达上限");
    case "unavailable":
      return write || step.action === "compute"
        ? tr("Service unavailable", "服务暂不可用")
        : tr("Source unavailable", "数据源暂不可用");
    case "invalid":
      return write ? tr("Request not accepted", "请求未获受理")
        : step.action === "compute" ? tr("Invalid calculation", "计算式或输入有误")
        : tr("Invalid inputs", "输入参数有误");
    case "data_issue": return tr("Insufficient data", "数据不足");
    case "limited": return tr("Search quota reached", "搜索额度已用完");
    default: return tr("Failed", "失败");
  }
}
