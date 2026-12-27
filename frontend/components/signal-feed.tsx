import { useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUp, Newspaper, Radio } from "lucide-react";
import { assets, money, type Asset, type Signal } from "../lib/demo";
import { triggered } from "../lib/signal-inbox";
import type { Job } from "../lib/studio";
import { useText } from "./language";
import { Coin } from "./art";
import { Sheet } from "./panels";

export type Message = {
  key: string;
  time: number;
  source: string;
  ref: string;
  symbol?: Asset;
  type: "price" | "social" | "news";
  title: string;
  detail: string;
  evidence?: string[];
};

// A short in-page replay for the built-in demo tasks only. New demo notifications are deduplicated in Activity.
const examples = {
  trends: [
    [
      "Cooling demand surfaces in AI infrastructure posts",
      "AI 基础设施讨论出现散热需求话题",
      "Several independent posts mention liquid cooling. Reposts are excluded from the sample.",
      "多位作者提到液冷，样本已排除转发。",
    ],
    [
      "Power supply overtakes chips in new posts",
      "供电话题的新帖数量超过芯片",
      "The latest sample has more new posts about grid capacity than chip supply.",
      "最新样本中，电网容量相关新帖多于芯片供应话题。",
    ],
    [
      "More authors are discussing data center costs",
      "讨论数据中心成本的作者增加",
      "Electricity prices and equipment costs are the two most frequent themes in this sample.",
      "电价和设备成本是这批示例中出现最多的两个主题。",
    ],
  ],
  briefing: [
    [
      "Two earnings releases mention higher spending",
      "两份财报提到支出增加",
      "The reports point to equipment purchases and new capacity as the main changes.",
      "报告显示，设备采购和新增产能是本期主要变化。",
    ],
    [
      "Capital spending guidance moves higher",
      "资本开支指引上调",
      "One company raised its spending outlook while leaving its sales forecast unchanged.",
      "一家公司的支出预期上调，销售预期维持不变。",
    ],
    [
      "Margin guidance stays flat despite higher costs",
      "成本上涨，利润率指引保持稳定",
      "The example release offsets higher input costs with improved utilization.",
      "示例公告显示，利用率提高抵消了投入成本的上涨。",
    ],
  ],
  "crypto-trends": [
    [
      "More authors mention payment rails",
      "支付网络相关讨论增加",
      "The sample shows more independent mentions of settlement networks.",
      "样本中独立提及结算网络的作者增加。",
    ],
    [
      "Stablecoin settlement enters the top topics",
      "稳定币结算进入热门话题",
      "Multiple authors are comparing cross-border settlement times.",
      "多位作者正在比较跨境结算速度。",
    ],
    [
      "Transfer fees draw renewed attention",
      "转账费再次引发关注",
      "The latest sample groups discussions of fees across three networks.",
      "最新样本汇总了三个网络的费用讨论。",
    ],
  ],
  "crypto-briefing": [
    [
      "A network upgrade enters testing",
      "一项网络升级进入测试阶段",
      "The release describes a test environment. No mainnet change is confirmed.",
      "公告描述的是测试环境，尚未确认主网变动。",
    ],
    [
      "An updated fee estimate was published",
      "费用估算已更新",
      "The sample release revises cost estimates for smaller transfers.",
      "示例公告调整了小额转账的费用估算。",
    ],
    [
      "Two protocol proposals move to review",
      "两项协议提案进入审核",
      "Both proposals are open for discussion. Neither is active yet.",
      "两项提案均在讨论中，尚未生效。",
    ],
  ],
} as const;
function relative(time: number, now: number, tr: ReturnType<typeof useText>) {
  const mins = Math.floor((now - time) / 60000);
  if (mins < 1) return tr("Just now", "刚刚");
  if (mins < 60) return tr(mins + "m ago");
  if (mins < 1440) return tr(Math.floor(mins / 60) + "h ago");
  return tr(Math.floor(mins / 1440) + "d ago", Math.floor(mins / 1440) + " 天前");
}
export function useSignalMessages(jobs: Job[], signals: Signal[], asOf: number) {
  const tr = useText();
  const [now, tick] = useState(asOf);
  useEffect(() => {
    tick(Date.now());
    const timer = setInterval(() => {
      if (!document.hidden) tick(Date.now());
    }, 5000);
    return () => clearInterval(timer);
  }, [asOf]);
  const messages: Message[] = [];
  for (const job of jobs) {
    if (job.delivery === "Keep in history only") continue;
    const social = job.type === "social";
    const base = {
      source: tr(job.title),
      ref: job.id,
      type: social ? ("social" as const) : ("news" as const),
    };
    for (const [i, r] of job.reports.entries()) {
      if (!r.sources.length) continue;
      // Old fixtures saved the same snapshot twice. Keep the latest copy.
      if (!r.createdAt && i > 0 && job.reports[i - 1].headline === r.headline) continue;
      const minutes = (social ? 4 : 38) + i * 1440 + (job.market === "crypto" ? 3 : 0);
      messages.push({
        ...base,
        key: job.id + "-run-" + (r.createdAt ?? i),
        time: r.createdAt ?? asOf - minutes * 60000,
        title: tr(r.headline),
        detail: tr(r.text),
        evidence: r.sources.map((s) => tr(s)),
      });
    }
    if (job.version !== 1 || !Object.hasOwn(examples, job.id)) continue;
    const samples = examples[job.id as keyof typeof examples];
    for (const [i, [en, zh, description, meaning]] of samples.entries()) {
      const seconds = i === 0 ? -(social ? 5700 : 10400) : (i - 1) * 60 + (social ? 15 : 45);
      const time = asOf + 1000 * (seconds + (job.market === "crypto" ? 10 : 0));
      if (time > now || (!job.active && seconds > 0)) continue;
      messages.push({
        ...base,
        key: job.id + "-sample-" + i,
        time,
        title: tr(en, zh),
        detail: tr(description, meaning),
      });
    }
  }
  for (const signal of signals) {
    const { symbol, pct } = signal;
    const { price, move } = assets[symbol];
    if (!triggered(signal, move)) continue;
    const percent = (move > 0 ? "+" : "") + move.toFixed(2) + "%";
    messages.push({
      key: "alert-" + signal.id,
      time: signal.createdAt ?? asOf - 18 * 60000,
      source: tr("Price alert", "价格提醒"),
      type: "price",
      symbol,
      ref: signal.id,
      title: tr(
        symbol + " " + percent + " since open, past your " + pct + "% threshold",
        symbol + " 较开盘 " + percent + "，越过 " + pct + "% 提醒阈值",
      ),
      detail: tr(
        `${symbol} is at ${money(price)}, ${percent} from the open. This alert did not place an order.`,
        `${symbol} 当前示例价为 ${money(price)}，较开盘 ${percent}。此提醒没有触发订单。`,
      ),
    });
  }
  messages.sort((a, b) => b.time - a.time);

  return { messages, now };
}

export function SignalFeed({
  jobs,
  signals,
  asOf,
  show,
  onRead,
  server = [],
}: {
  jobs: Job[];
  signals: Signal[];
  asOf: number;
  show: (ref: string) => void;
  onRead: (key: string) => void;
  // Worker deliveries from the account, shown above the local demo feed.
  server?: { key: string; title: string; source: string; time: number; open: () => void }[];
}) {
  const tr = useText();
  const { messages, now } = useSignalMessages(jobs, signals, asOf);
  const [reading, read] = useState<Message>();
  const [held, hold] = useState<number>();
  const feed = useRef<HTMLDivElement>(null);
  const visible = held === undefined ? messages : messages.filter((m) => m.time <= held);
  const unread = messages.length - visible.length;
  return (
    <section className="card signal-preview">
      <div className="line section-title">
        <h2>
          {tr("Signals")}
          <small>
            {server.length ? tr("Server + demo", "服务端 + 示例") : tr("Demo feed", "示例消息")}
          </small>
        </h2>
        <button className="subtle" onClick={() => show("")}>
          {tr("Manage", "管理")} <ArrowRight />
        </button>
      </div>
      {unread > 0 && (
        <button
          className="new-messages"
          onClick={() => {
            hold(undefined);
            feed.current?.scrollTo(0, 0);
          }}
        >
          <ArrowUp size={14} />
          {tr(unread + " new", unread + " 条新消息")}
        </button>
      )}
      <div
        ref={feed}
        className="signal-stream"
        tabIndex={0}
        role="region"
        aria-label={tr("Signal updates", "信号消息")}
        onScroll={(e) => {
          if (e.currentTarget.scrollTop < 6) hold(undefined);
          else if (held === undefined) hold(Math.max(now, messages[0]?.time ?? now));
        }}
      >
        {server.map((m) => (
          <button className="signal-message" key={m.key} data-server={m.key} onClick={m.open}>
            <span className="event-icon signal">
              <Radio size={17} />
            </span>
            <span className="message-copy">
              <span className="line">
                <small>{m.source}</small>
                <time dateTime={new Date(m.time).toISOString()}>{relative(m.time, now, tr)}</time>
              </span>
              <b>{m.title}</b>
            </span>
          </button>
        ))}
        {visible.map((m) => (
          <button
            className="signal-message"
            key={m.key}
            onClick={() => {
              read(m);
              onRead(m.key);
            }}
          >
            {m.symbol ? (
              <Coin asset={m.symbol} size={33} />
            ) : (
              <span className={"event-icon " + (m.type === "social" ? "signal" : "update")}>
                {m.type === "social" ? <Radio size={17} /> : <Newspaper size={16} />}
              </span>
            )}
            <span className="message-copy">
              <span className="line">
                <small>{m.source}</small>
                <time dateTime={new Date(m.time).toISOString()}>{relative(m.time, now, tr)}</time>
              </span>
              <b>{m.title}</b>
            </span>
          </button>
        ))}
        {!messages.length && !server.length && (
          <p className="empty">
            {tr("Reports and triggered alerts will appear here.", "研究报告和触发的提醒会显示在这里。")}
          </p>
        )}
      </div>
      {reading && (
        <Sheet title={tr("Signal update", "信号消息")} close={() => read(undefined)}>
          <div className="sheet-body stack">
            <div className="line">
              <span className="tag">{tr("Demo snapshot", "示例快照")}</span>
              <time>{relative(reading.time, now, tr)}</time>
            </div>
            <small>{reading.source}</small>
            <h2>{reading.title}</h2>
            <p>{reading.detail}</p>
            {reading.evidence && (
              <div className="stack">
                {reading.evidence.map((item) => (
                  <small key={item}>{item}</small>
                ))}
              </div>
            )}
            <button
              className="secondary"
              onClick={() => {
                read(undefined);
                show(reading.ref);
              }}
            >
              {reading.symbol
                ? tr("View price alert", "查看价格提醒")
                : tr("View research task", "查看研究任务")}
              <ArrowRight />
            </button>
          </div>
        </Sheet>
      )}
    </section>
  );
}
