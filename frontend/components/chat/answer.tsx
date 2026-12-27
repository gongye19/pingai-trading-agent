import { useEffect, useState, useDeferredValue, useMemo, type ReactNode } from "react";
import { marked, type MarkedToken, type Token, type Tokens } from "marked";
import type { Progress, StageProgress, StepProgress, createPreview } from "../../lib/chat/sessions";
import { useText } from "../shared/language";

// Use the lexer only. Do not load images, parse HTML or spread token attributes into the DOM.
function render(tokens: Token[], depth = 0): ReactNode {
  if (depth > 25) return null;
  const children = (items: Token[]) => render(items, depth + 1);
  return (tokens as MarkedToken[]).map((t, i) => {
    switch (t.type) {
      case "text":
        return t.tokens ? children(t.tokens) : t.text;
      case "image":
      case "escape":
        return t.text;
      case "br":
        return <br key={i} />;
      case "hr":
        return <hr key={i} />;
      case "strong":
        return <strong key={i}>{children(t.tokens)}</strong>;
      case "em":
        return <em key={i}>{children(t.tokens)}</em>;
      case "del":
        return <del key={i}>{children(t.tokens)}</del>;
      case "codespan":
        return <code key={i}>{t.text}</code>;
      case "code":
        return (
          <pre key={i} tabIndex={0}>
            <code>{t.text}</code>
          </pre>
        );
      case "heading": {
        const Tag = t.depth === 1 ? "h2" : t.depth === 2 ? "h3" : "h4";
        return <Tag key={i}>{children(t.tokens)}</Tag>;
      }
      case "paragraph":
        return <p key={i}>{children(t.tokens)}</p>;
      case "blockquote":
        return <blockquote key={i}>{children(t.tokens)}</blockquote>;
      case "list": {
        const Tag = t.ordered ? "ol" : "ul";
        return (
          <Tag key={i} start={typeof t.start === "number" ? t.start : undefined}>
            {t.items.map((item, j) => (
              <li key={j}>{children(item.tokens)}</li>
            ))}
          </Tag>
        );
      }
      case "link": {
        const label = children(t.tokens);
        if (!/^https?:\/\//i.test(t.href) || !URL.canParse(t.href)) return label;
        return (
          <a key={i} href={t.href} target="_blank" rel="noopener noreferrer">
            {label}
          </a>
        );
      }
      case "table": {
        const row = (cells: Tokens.TableCell[], j: number) => (
          <tr key={j}>
            {cells.map((cell, k) => {
              const Cell = cell.header ? "th" : "td";
              return (
                <Cell key={k} style={{ textAlign: cell.align ?? "left" }}>
                  {children(cell.tokens)}
                </Cell>
              );
            })}
          </tr>
        );
        return (
          <div className="answer-table" tabIndex={0} key={i}>
            <table>
              <thead>{row(t.header, 0)}</thead>
              <tbody>{t.rows.map(row)}</tbody>
            </table>
          </div>
        );
      }
      default:
        return null;
    }
  });
}

export function Answer({ text }: { text: string }) {
  const value = useDeferredValue(text);
  const formatted = useMemo(() => {
    try {
      return render(marked.lexer(value, { gfm: true, breaks: true }));
    } catch {
      return <p>{value}</p>;
    }
  }, [value]);
  return <div className="answer">{formatted}</div>;
}

const labels = {
  research: ["Research", "检索资料"],
  market: ["Market data", "查询行情"],
  account: ["Account", "查询账户"],
  experiment: ["Experiment check", "实验检查"],
  monitor: ["Monitoring check", "跟踪检查"],
  memory: ["Memory check", "记忆检查"],
  review: ["Review", "复核请求"],
} as const;

// English, Chinese, then both again with the ticker in place of {s}.
const actionText: Record<StepProgress["action"], readonly string[]> = {
  check_order: ["Checking order status", "查询订单状态"],
  check_price: ["Checking prices", "查询行情", "Checking {s} price", "查询 {s} 行情"],
  compute: ["Computing figures", "计算数据"],
  control_task: ["Updating a task", "更新任务"],
  find_hyperliquid_market: ["Finding Hyperliquid markets", "查找 Hyperliquid 市场"],
  prepare_order_alert: [
    "Preparing an alert with an order for review",
    "准备带下单的提醒待确认",
    "Preparing a {s} alert with an order for review",
    "准备 {s} 带下单提醒待确认",
  ],
  prepare_publish: ["Preparing the strategy for review", "准备发布策略待确认"],
  prepare_trade: [
    "Preparing a Testnet order for review",
    "准备 Testnet 订单待确认",
    "Preparing a {s} Testnet order for review",
    "准备 {s} Testnet 订单待确认",
  ],
  read_candles: ["Reading candles", "读取 K 线", "Reading {s} candles", "读取 {s} K 线"],
  read_defi: ["Reading DeFi data", "读取 DeFi 数据"],
  read_experiment: ["Reading experiment results", "读取实验结果"],
  read_fundamentals: [
    "Reading fundamentals",
    "读取基本面",
    "Reading {s} fundamentals",
    "读取 {s} 基本面",
  ],
  read_funding: [
    "Reading funding rates",
    "读取资金费率",
    "Reading {s} funding",
    "读取 {s} 资金费率",
  ],
  read_market: [
    "Reading market data",
    "读取盘口数据",
    "Reading the {s} market",
    "读取 {s} 盘口与资金费率",
  ],
  read_news: ["Reading news", "读取新闻"],
  read_order_book: [
    "Reading the order book",
    "读取订单簿",
    "Reading the {s} order book",
    "读取 {s} 订单簿",
  ],
  read_price_history: [
    "Reading price history",
    "读取历史价格",
    "Reading {s} price history",
    "读取 {s} 历史价格",
  ],
  read_search_trends: ["Checking search trends", "查看搜索趋势"],
  read_sentiment: ["Checking market sentiment", "查看市场情绪"],
  read_testnet_account: ["Reading Testnet positions and balance", "读取 Testnet 持仓与余额"],
  read_testnet_history: ["Reading Testnet orders and fills", "读取 Testnet 订单与成交"],
  read_workspace: ["Reading your workspace records", "读取工作区记录"],
  read_x_posts: ["Reading X posts", "读取 X 帖子"],
  read_yields: ["Reading Treasury yields", "读取美债收益率"],
  save_memory: ["Saving a preference", "保存偏好"],
  search_news: ["Searching news", "搜索新闻"],
  search_tickers: ["Searching tickers", "搜索代码"],
  search_web: ["Searching the web", "搜索网页"],
  send_trade: [
    "Sending the Testnet order",
    "发送 Testnet 订单",
    "Sending the {s} Testnet order",
    "发送 {s} Testnet 订单",
  ],
  start_alert: ["Setting up an alert", "设置提醒", "Setting up a {s} alert", "设置 {s} 提醒"],
  start_backtest: ["Starting a backtest", "启动回测", "Starting a {s} backtest", "启动 {s} 回测"],
  start_idea_check: [
    "Starting an idea check",
    "启动想法验证",
    "Starting an idea check on {s}",
    "启动 {s} 想法验证",
  ],
  start_order_alert: [
    "Arming the alert with an order",
    "启用带下单的提醒",
    "Arming the {s} alert with an order",
    "启用 {s} 带下单提醒",
  ],
  start_publish: ["Starting the strategy", "启动策略"],
  start_task: ["Starting a research task", "启动研究任务"],
};

export function stepLabel(step: StepProgress, tr: (en: string, zh: string) => string) {
  const [en, zh, withEn, withZh] = actionText[step.action];
  return step.symbol && withEn && withZh
    ? tr(withEn, withZh).replace("{s}", step.symbol)
    : tr(en, zh);
}

type Live = ReturnType<typeof createPreview>;
function Duration({ ms }: { ms: number }) {
  const tr = useText();
  const seconds = Math.floor(ms / 1000),
    m = Math.floor(seconds / 60);
  return (
    <span className="process-time">
      {m > 0 && m + tr("m ", "分 ")}
      {seconds % 60}
      {tr("s", "秒")}
    </span>
  );
}

function Elapsed({ live }: { live: Live }) {
  const [ms, set] = useState(live.elapsed);
  useEffect(() => {
    const timer = setInterval(() => set(live.elapsed()), 1000);
    return () => clearInterval(timer);
  }, [live]);
  return <Duration ms={ms} />;
}

export function Steps({
  steps = [],
  live,
  durationMs,
}: {
  steps?: Progress[];
  live?: Live;
  durationMs?: number;
}) {
  const calls = steps.filter((s): s is StepProgress => "step" in s);
  if (calls.length) return <CallSteps calls={calls} live={live} durationMs={durationMs} />;
  return (
    <StageSteps
      steps={steps.filter((s): s is StageProgress => "stage" in s)}
      live={live}
      durationMs={durationMs}
    />
  );
}

function Timing({ live, durationMs }: { live?: Live; durationMs?: number }) {
  return live ? <Elapsed live={live} /> : durationMs != null ? <Duration ms={durationMs} /> : null;
}

// Each call by what it did, with its own state. Identical calls are counted once.
function CallSteps({
  calls,
  live,
  durationMs,
}: {
  calls: StepProgress[];
  live?: Live;
  durationMs?: number;
}) {
  const tr = useText();
  // Open while the reply streams, closed once it is saved; the person can toggle it.
  const [open, setOpen] = useState(Boolean(live));
  const active = live ? calls.findLast((s) => s.status === "start") : undefined;
  const failed = calls.filter((s) => s.status === "failed").length;
  const rows = new Map<string, { step: StepProgress; label: string; n: number }>();
  for (const step of calls) {
    const label = stepLabel(step, tr),
      key = label + "\u0000" + step.status;
    const row = rows.get(key);
    if (row) row.n += 1;
    else rows.set(key, { step, label, n: 1 });
  }
  const state = (s: StepProgress) =>
    s.status === "done"
      ? tr("done", "完成")
      : s.status === "failed"
        ? tr("failed", "失败")
        : live
          ? tr("in progress", "进行中")
          : tr("not finished", "未完成");
  // Between the last call and the first words of the answer, the latest call and
  // its state stay in the title instead of a generic "Responding".
  const latest = live?.latest() ?? calls[calls.length - 1];
  const title = active
    ? stepLabel(active, tr)
    : live
      ? stepLabel(latest, tr) + " · " + state(latest)
      : calls.length === 1
        ? stepLabel(calls[0], tr)
        : tr(calls.length + " steps", calls.length + " 项步骤");
  const cls = "answer-steps call-steps" + (live ? " pending-steps" : "");
  const line = (
    <>
      <i aria-hidden="true" />
      <span aria-live={live ? "polite" : undefined}>{title}</span>
      {!live && failed > 0 && (
        <span className="steps-failed">{tr(failed + " failed", failed + " 项失败")}</span>
      )}
      <Timing live={live} durationMs={durationMs} />
    </>
  );
  if (!live && calls.length === 1 && calls[0].status === "done")
    return <div className={cls}>{line}</div>;
  return (
    <details className={cls} open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {line}
        <span className="step-chevron" aria-hidden="true">
          ›
        </span>
      </summary>
      <ol>
        {[...rows.values()].map(({ step, label, n }) => (
          <li
            key={label + step.status}
            className={"step-" + (live || step.status !== "start" ? step.status : "open")}
          >
            <b aria-hidden="true" />
            {label}
            {n > 1 && " ×" + n}
            <span className="step-state">{state(step)}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

// Servers before 2026-12-27 and older saved turns name only the kind of work.
function StageSteps({
  steps,
  live,
  durationMs,
}: {
  steps: StageProgress[];
  live?: Live;
  durationMs?: number;
}) {
  const tr = useText();
  const counts = new Map<StageProgress["stage"], number>();
  for (const { stage } of steps)
    if (Object.hasOwn(labels, stage)) counts.set(stage, (counts.get(stage) ?? 0) + 1);
  if (!live && !counts.size && durationMs == null) return null;
  const active = steps.findLast((s) => s.status === "start" && counts.has(s.stage));
  const label = (stage: StageProgress["stage"]) => {
    const [en, zh] = labels[stage];
    return tr(en, zh);
  };
  const title = live
    ? active
      ? label(active.stage)
      : tr("Responding", "正在回复")
    : counts.size === 1
      ? label([...counts.keys()][0])
      : counts.size
        ? tr(counts.size + " steps", counts.size + " 项步骤")
        : tr("Response time", "回复用时");
  const line = (
    <>
      <i aria-hidden="true" />
      <span aria-live={live ? "polite" : undefined}>{title}</span>
      <Timing live={live} durationMs={durationMs} />
    </>
  );
  const cls = "answer-steps" + (live ? " pending-steps" : "");
  if (!counts.size || (counts.size === 1 && !live && steps.length === 1))
    return <div className={cls}>{line}</div>;
  return (
    <details className={cls}>
      <summary>
        {line}
        <span className="step-chevron" aria-hidden="true">
          ›
        </span>
      </summary>
      <ol>
        {[...counts].map(([stage, n]) => (
          <li key={stage}>
            {label(stage)}
            {n > 1 && " ×" + n}
          </li>
        ))}
      </ol>
    </details>
  );
}
