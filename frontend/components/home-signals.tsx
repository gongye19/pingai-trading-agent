import { useState } from "react";
import { Sheet } from "./panels";
import { ArrowRight, FlaskConical, Layers, Newspaper, Radio } from "lucide-react";
import { triggers, type WorkEvent, type WorkItem } from "../lib/operations";
import { Coin } from "./art";
import { useText } from "./language";
import { useOps } from "./operations";

// Worker deliveries for this account: reports, price checks, strategy and idea notices.
export function HomeSignals({ open }: { open: (event: WorkEvent, item?: WorkItem) => void }) {
  const tr = useText(),
    ops = useOps();
  const [all, showAll] = useState(false);
  const now = Date.now();
  const kinds: Record<string, string> = {
    alert: tr("Price alert", "价格提醒"),
    task: tr("Research report", "研究报告"),
    strategy: tr("Strategy", "策略"),
    idea: tr("Idea check", "想法验证"),
  };
  const messages = triggers(ops.events).sort(
    (a, b) => Date.parse(b.created) - Date.parse(a.created),
  );
  const rows = (items: WorkEvent[]) =>
    items.map((e) => {
      const item = ops.items.find((i) => i.id === e.ref);
      const Icon =
        e.kind === "task"
          ? Newspaper
          : e.kind === "strategy"
            ? Layers
            : e.kind === "idea"
              ? FlaskConical
              : Radio;
      return (
        <button
          className={"signal-message" + (e.unread ? " unread" : "")}
          key={e.id}
          onClick={() => {
            showAll(false);
            open(e, item);
          }}
        >
          {e.kind === "alert" && item?.spec.symbol ? (
            <Coin asset={item.spec.symbol} size={33} />
          ) : (
            <span className={"event-icon " + (e.kind === "task" ? "update" : "signal")}>
              <Icon size={16} />
            </span>
          )}
          <span className="message-copy">
            <span className="line">
              <small>{kinds[e.kind] ?? e.kind}</small>
              <time dateTime={e.created}>{ago(e.created, now, tr)}</time>
            </span>
            <b title={e.title}>{e.title}</b>
          </span>
        </button>
      );
    });
  return (
    <section className="card signal-preview">
      <div className="line section-title">
        <h2>{tr("Signals")}</h2>
        <button className="subtle" disabled={!messages.length} onClick={() => showAll(true)}>
          {tr("View all")} <ArrowRight />
        </button>
      </div>
      {all && (
        <Sheet title={tr("Signal updates", "信号消息")} close={() => showAll(false)}>
          <div className="sheet-body signal-history">{rows(messages)}</div>
        </Sheet>
      )}
      <div className="signal-stream">
        {rows(messages.slice(0, 5))}
        {!messages.length && (
          <p className="empty">
            {ops.loading
              ? tr("Loading…", "加载中…")
              : tr(
                  "Reports and triggered alerts will appear here.",
                  "研究报告和触发的提醒会显示在这里。",
                )}
          </p>
        )}
      </div>
    </section>
  );
}

function ago(time: string, now: number, tr: ReturnType<typeof useText>) {
  const mins = Math.max(0, Math.floor((now - Date.parse(time)) / 60000));
  if (!Number.isFinite(mins)) return "";
  if (mins < 1) return tr("Just now", "刚刚");
  if (mins < 60) return tr(mins + "m ago", mins + " 分钟前");
  if (mins < 1440) return tr(Math.floor(mins / 60) + "h ago", Math.floor(mins / 60) + " 小时前");
  return tr(Math.floor(mins / 1440) + "d ago", Math.floor(mins / 1440) + " 天前");
}
