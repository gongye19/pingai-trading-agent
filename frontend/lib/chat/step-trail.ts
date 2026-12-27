import type { Progress, StepProgress } from "./sessions";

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
  if (step.action === "read_news" || step.action === "search_news")
    return tr(n === 1 ? "1 article" : n + " articles", n + " 篇");
  return tr(n === 1 ? "1 result" : n + " results", n + " 条");
}
