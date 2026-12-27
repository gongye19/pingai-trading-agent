import { info, interpret, label, money, marketQuestion, mentionedAssets, type Data } from "./demo";
import type { Session, Turn, Scope } from "../chat/sessions";
type Translate = (en: string, zh?: string) => string;
export function scopeName(scope: Scope, tr: Translate) {
  switch (scope.entry) {
    case "strategy":
      return tr("Strategy review", "策略复盘");
    case "market":
      return tr("Market updates", "市场资讯");
    case "notebook":
      return tr("Notebook");
    case "workspace":
      return tr("AI Workspace");
  }
}

// Local preview. Never dispatch a tool from the text of a conversation or a saved note.
export function respond(
  session: Session,
  question: string,
  data: Pick<Data, "strategies" | "events">,
  tr: Translate,
  context: { note?: string; preferences?: string[] } = {},
): Turn {
  const { scope, turns } = session;
  const { asset, rule } = interpret(question);
  const symbol = mentionedAssets(question).length ? asset : turns.at(-1)?.symbol;
  const answer = (text: string, evidence: string): Turn => ({
    question,
    answer: tr(text),
    evidence,
    symbol,
  });
  if (scope.entry === "notebook" && context.note) {
    const excerpt = context.note.trim().split(/\n+/)[0].slice(0, 180);
    const tickers = mentionedAssets(context.note);
    const clarify = /跌|drop|fall|dip/i.test(context.note)
      ? tr(
          "Which price should we compare against, and how far back should we test?",
          "跌幅相对哪一天的价格计算？打算回测多久？",
        )
      : tr(
          "What would confirm this view, and what would change your mind?",
          "哪些证据能支持这个观点？什么情况会让你改变判断？",
        );
    return answer(
      (tickers.length ? tickers.join(" · ") + "\n" : "") +
        tr("From your note", "笔记摘录") +
        "\n“" +
        excerpt +
        "”\n\n" +
        clarify,
      tr("Selected note only · Local excerpt", "仅当前笔记 · 本地摘录"),
    );
  }
  if (scope.entry === "strategy") {
    const strategy = data.strategies.find((s) => s.id === scope.strategy);
    const event = data.events.find((e) => e.strategy === scope.strategy);
    if (!strategy) return answer(tr("This strategy is unavailable.", "该策略不可用。"), tr("Strategy"));
    const pnl = strategy.pnl === null ? tr("No fills") : money(strategy.pnl, true);
    return answer(
      strategy.name +
        " · " +
        tr("Net P&L") +
        " " +
        pnl +
        "\n" +
        (event ? tr(event.detail) : tr("No activity for this strategy yet.")),
      tr(label(strategy)),
    );
  }
  if (scope.entry !== "market" && (rule || /backtest|回测|买入|\bbuy\b/i.test(question))) {
    return answer(
      tr(
        "Which reference price should we use? What lookback, holding period and amount do you have in mind?",
        "要相对哪天的价格计算涨跌？请告诉我回测区间、持有期和金额。",
      ),
      rule ? tr(label(rule)) : tr("Experiment idea"),
    );
  }
  if (scope.entry === "notebook")
    return answer(
      tr(
        "This note can be the starting point for a signal or an experiment. What event should we observe and over which period?",
        "可以用这条笔记创建信号或实验。想观察什么事件，观察多长时间？",
      ),
      tr("Notebook"),
    );
  const markets = scope.entry === "market" ? scope.markets : (["stocks", "crypto"] as const);
  const quotes = marketQuestion(question, [...markets]);
  if (
    !quotes.length &&
    symbol &&
    !mentionedAssets(question).length &&
    /price|quote|how much|多少|价格|涨跌/i.test(question)
  )
    quotes.push(...marketQuestion(symbol, [...markets]));
  if (quotes.length)
    return {
      ...answer(
        quotes
          .map(
            (a) =>
              a +
              "  " +
              money(info(a).price) +
              "  " +
              (info(a).move > 0 ? "+" : "") +
              info(a).move +
              "%",
          )
          .join("\n"),
        tr("Demo snapshot · Change since open", "示例行情 · 较开盘涨跌"),
      ),
      symbol: quotes.length === 1 ? quotes[0] : undefined,
    };
  return answer(
    scope.entry === "market"
      ? tr(
          "This session only covers the selected markets. Ask about the largest move or a ticker.",
          "此会话仅查询创建时关注的市场。可以问涨幅最大的是谁，或输入标的代码。",
        )
      : tr(
          "I can look up sample quotes or help frame a test. Which ticker or condition should we start with?",
          "我可以查示例行情或帮你整理实验条件。想先看哪个标的或条件？",
        ),
    scopeName(scope, tr),
  );
}
