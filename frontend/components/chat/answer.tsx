import { fallbackText, priceLabel, quoteTime, sourceName } from "../../lib/api/sources";
import { Check, ChevronRight, Clock3, Minus, X } from "lucide-react";
import { failureLabel, phaseLabel, resultCount, stepTrail } from "../../lib/chat/step-trail";
import {
  useRef,
  useLayoutEffect,
  useEffect,
  useState,
  useSyncExternalStore,
  useDeferredValue,
  useMemo,
  type ReactNode,
} from "react";
import { marked, type MarkedToken, type Token, type Tokens } from "marked";
import type { Progress, StepProgress, createPreview } from "../../lib/chat/sessions";
import { receiptState } from "../../lib/accounts/execution";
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
  return value ? <div className="answer">{formatted}</div> : null;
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
  read_news: ["News", "新闻"],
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
  search_news: ["News search", "新闻搜索"],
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
    : [tr(en, zh), step.symbol].filter(Boolean).join(" · ");
}

type Live = ReturnType<typeof createPreview>;
function LivePhase({ live, rows }: { live: Live; rows: Progress[] }) {
  const tr = useText();
  const phase = useSyncExternalStore(live.subscribe, live.phase, live.phase);
  return <span className="reply-phase">{phaseLabel(phase, rows, tr)}</span>;
}

function Duration({ ms }: { ms: number }) {
  const tr = useText();
  const seconds = Math.floor(ms / 1000),
    m = Math.floor(seconds / 60);
  return (
    <span className="process-time">
      <Clock3 size={12} aria-hidden />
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

function stepFacts(step: StepProgress, tr: (en: string, zh: string) => string) {
  const d = step.detail;
  if (!d) return "";
  const facts = [];
  if (d.interval) facts.push(d.interval);
  if (
    d.bars != null &&
    (step.action !== "read_candles" || d.count == null || step.status !== "done")
  )
    facts.push(tr(d.bars + " bars requested", "请求 " + d.bars + " 根"));
  if (d.days != null) facts.push(tr(d.days + " days", d.days + " 天"));
  if (d.hours != null) facts.push(tr(d.hours + " h", d.hours + " 小时"));
  if (d.depth != null) facts.push(tr("Depth ", "深度 ") + d.depth);
  if (d.side) facts.push(d.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出"));
  if (d.usd) facts.push("$" + d.usd);
  if (d.quantity) facts.push(tr("Qty ", "数量 ") + d.quantity);
  if (d.leverage && d.cross != null)
    facts.push(d.leverage + "× " + (d.cross ? tr("Cross", "全仓") : tr("Isolated", "逐仓")));
  if (d.positions != null) facts.push(tr("Positions ", "持仓 ") + d.positions);
  if (d.orders != null) facts.push(tr("Open orders ", "挂单 ") + d.orders);
  if (d.minutes != null) facts.push(tr(d.minutes + " min", d.minutes + " 分钟"));
  if (d.intervalSeconds != null)
    facts.push(tr("Every " + d.intervalSeconds + " s", "每 " + d.intervalSeconds + " 秒"));
  if (d.threshold && d.direction) {
    const above = d.direction === "above";
    facts.push(
      d.basis === "utc_open"
        ? tr("From UTC open ", "较 UTC 开盘 ") + (above ? "≥ +" : "≤ −") + d.threshold + "%"
        : (above ? "≥ " : "≤ ") + d.threshold,
    );
  }
  const count = resultCount(step, tr);
  if (count) facts.push(count);
  if (d.matches) facts.push(d.matches.join(", "));
  const type = d.priceType ?? (d.price && d.venue === "alpha-vantage" ? "close" : undefined);
  const priceTitle = type === "close" || type === "mid" ? priceLabel(type, tr) : tr("Price", "价格");
  if (d.price) facts.push(priceTitle + " " + d.price);
  if (type && (!d.price || type === "delayed" || type === "latest")) facts.push(priceLabel(type, tr));
  if (d.venue) facts.push(sourceName(d.venue));
  if (d.asOf) facts.push(quoteTime(d.asOf, tr));
  else if (d.tradingDay) facts.push(d.tradingDay);
  if (d.fallbackReason) facts.push(fallbackText(d.fallbackReason, tr));
  if (d.bid) facts.push(tr("Bid ", "买一 ") + d.bid);
  if (d.ask) facts.push(tr("Ask ", "卖一 ") + d.ask);
  if (d.state) facts.push(receiptState(d.state, tr));
  return facts.join(" · ");
}

// Keep all rows in the DOM. Wrapped tool results may make the last three
// entries taller than three ordinary lines, including after a resize.
function StepList({ count, children }: { count: number; children: ReactNode }) {
  const tr = useText();
  const list = useRef<HTMLOListElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    const el = list.current!;
    const fit = () => {
      if (!el.clientWidth) {
        follow.current = true;
        return;
      }
      const tail = Array.from(el.children).slice(-3);
      el.style.maxHeight = tail.reduce((height, row) => height + row.clientHeight, 0) + "px";
      if (follow.current) el.scrollTop = el.scrollHeight;
    };
    fit();
    const observer = new ResizeObserver(fit);
    for (const row of el.children) observer.observe(row);
    return () => observer.disconnect();
  }, [count]);

  return (
    <ol
      ref={list}
      tabIndex={count > 3 ? 0 : undefined}
      aria-label={tr("Execution steps", "执行步骤")}
      onScroll={({ currentTarget: el }) => {
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight <= 1;
      }}
      onWheel={(event) => {
        if (count <= 3) return;
        event.stopPropagation();
        if (event.deltaY < 0 && event.currentTarget.scrollTop > 0) follow.current = false;
      }}
    >
      {children}
    </ol>
  );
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
  const tr = useText();
  const { rows, failed } = stepTrail(steps);
  if (!live && !rows.length && durationMs == null) return null;
  const heading = (
    <>
      {live && <LivePhase live={live} rows={rows} />}
      {rows.length ? (
        <span>{tr(rows.length === 1 ? "1 step" : rows.length + " steps", rows.length + " 个步骤")}</span>
      ) : !live && <span>{tr("Response time", "回复用时")}</span>}
      {failed > 0 && (
        <span className="steps-failed">{tr(failed + " failed", failed + " 项失败")}</span>
      )}
      {live ? <Elapsed live={live} /> : durationMs != null && <Duration ms={durationMs} />}
    </>
  );
  const list = rows.length > 0 && (
    <StepList count={rows.length}>
      {rows.map((s, i) => {
        const status = s.status === "start" && !live ? "open" : s.status;
        const label =
          status === "start"
            ? tr("In progress", "进行中")
            : status === "done"
              ? tr("Finished", "已结束")
              : status === "failed" && "step" in s
                ? failureLabel(s, tr)
                : tr("Unfinished", "未完成");
        const Icon = status === "done" ? Check : status === "failed" ? X : Minus;
        const facts = "step" in s && stepFacts(s, tr);
        return (
          <li key={"step" in s ? s.step : "stage-" + i} className={"step-" + status}>
            <span className="step-marker" role="img" aria-label={label} title={label}>
              {status === "start" ? <b /> : <Icon size={11} strokeWidth={2.6} aria-hidden />}
            </span>
            <div className="step-content">
              <span className="step-name">
                {"step" in s ? stepLabel(s, tr) : tr(labels[s.stage][0], labels[s.stage][1])}
              </span>
              {facts && <span className="step-detail">{facts}</span>}
              {(status === "failed" || status === "open") && (
                <span className="step-state" aria-hidden>
                  {label}
                </span>
              )}
            </div>
          </li>
        );
      })}
    </StepList>
  );
  if (live || !rows.length)
    return (
      <div className={"answer-steps call-steps" + (live ? " pending-steps" : "")}>
        <div className="step-heading">{heading}</div>
        {list}
      </div>
    );
  return (
    <details
      className="answer-steps call-steps"
      onToggle={({ currentTarget }) => {
        if (currentTarget.open) currentTarget.scrollIntoView({ block: "nearest" });
      }}
    >
      <summary>
        {heading}
        <ChevronRight className="step-chevron" size={14} aria-hidden />
      </summary>
      {list}
    </details>
  );
}
