import type { Trial } from "./studio";

export function facts(t: Trial) {
  if (!t.result) return;
  const r = t.result;
  return {
    buys: r.fills.length,
    exits: r.exits,
    netUSD: r.net.toFixed(2),
    returnPct: ((r.net * 100) / t.capital).toFixed(2) + "%",
    maxDrawdownPct: r.drawdown.toFixed(2) + "%",
  };
}

// Answer direct requests for the latest ledger figures without model arithmetic.
export function latestFigures(question: string, trials: Trial[]) {
  if (
    !/刚才|上次|这次|此次|最近一次|这[个份]?(?:实验|回测)|latest|last (?:run|backtest)|this (?:run|backtest)/i.test(
      question,
    ) ||
    !/买入次数|买了几次|最大回撤|盈亏|收益|drawdown|how many buys|p&l|return/i.test(question) ||
    /比较|改为|改成|调整|如果|为什么|原因|分析|解释|重跑|再跑|对比|why|compare|change|analy[sz]e|explain|what if|rerun/i.test(
      question,
    )
  )
    return;
  const t = trials.find((t) => t.remote);
  if (!t || t.state !== "Completed") return;
  const f = facts(t);
  if (!f) return;
  const label = t.remote!.plan.name;
  const answer = /[\u4e00-\u9fff]/.test(question)
    ? label +
      " · 买入 " +
      f.buys +
      " 次，卖出 " +
      f.exits +
      " 次。净盈亏 " +
      f.netUSD +
      " 美元，收益率 " +
      f.returnPct +
      "，最大回撤 " +
      f.maxDrawdownPct +
      "。"
    : label +
      " · " +
      f.buys +
      " buys, " +
      f.exits +
      " exits. Net P&L " +
      f.netUSD +
      " USD, return " +
      f.returnPct +
      ", max drawdown " +
      f.maxDrawdownPct +
      ".";
  return { answer, evidence: "Yahoo Finance · " + t.id, question };
}
