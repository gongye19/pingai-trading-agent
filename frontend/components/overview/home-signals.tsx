import { MarketExamples } from "../shared/market-examples";
import { delivery } from "../signals/notification";
import { Heading } from "./overview";
import { Newspaper, Radio } from "lucide-react";
import { monitorName, monitorPage, signalLabel, signalUpdates } from "../../lib/signals/monitors";
import type { WorkEvent, WorkItem } from "../../lib/api/operations";
import { Coin } from "../shared/art";
import { useText } from "../shared/language";
import { useOps } from "../operations/operations";

// Only deliveries from scheduled research and notification-only price alerts.
export function HomeSignals({
  open,
  openMonitor,
  viewAll,
}: {
  open: (event: WorkEvent, item?: WorkItem) => void;
  openMonitor: (id: string) => void;
  viewAll: () => void;
}) {
  const tr = useText(),
    ops = useOps();
  const now = Date.now();
  const messages = signalUpdates(ops.items, ops.notifications);
  const verified = ops.enabled && !ops.loading && !ops.offline;
  const monitoring = verified && !messages.length ? ops.items.filter(i =>
    i.kind === "alert" && i.state === "active" && monitorPage(i) === "signals" &&
    !i.execution && !i.id.startsWith("sample-") && i.spec.symbol && i.spec.threshold != null &&
    (i.spec.direction === "above" || i.spec.direction === "below")).slice(0, 5) : [];
  if (verified && (ops.publicSite || ops.researchOnly) && !messages.length && !monitoring.length)
    return (
      <section className="card signal-preview">
        <Heading title={tr("Signals")} action={viewAll} />
        <MarketExamples kind="signals" />
      </section>
    );
  const rows = messages.slice(0, 5).map((e) => {
    const item = ops.items.find((i) => i.id === e.ref && i.kind === e.kind);
    const { label, title } = delivery(e, ops.items, tr);
    const Icon = e.kind === "task" ? Newspaper : Radio;
    return (
      <button
        className={"signal-message" + (e.unread ? " unread" : "")}
        key={e.id}
        onClick={() => open(e, item)}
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
            <small>{label}</small>
            <time dateTime={e.created}>{ago(e.created, now, tr)}</time>
          </span>
          <b title={e.title}>{title}</b>
        </span>
      </button>
    );
  });
  return (
    <section className="card signal-preview">
      <Heading title={tr("Signals")} action={viewAll} />
      <div className="signal-stream">
        {rows}
        {monitoring.map(item => {
          const symbol = item.spec.symbol!;
          const source = signalLabel(item, symbol).market ?? "Testnet";
          return (
            <button key={item.id} className="signal-message" data-monitor={item.id}
              onClick={() => openMonitor(item.id)}>
              <Coin asset={symbol.split(":").at(-1)!} size={33} />
              <span className="message-copy">
                <span className="line">
                  <small>{source}</small>
                  <small className="monitoring-state">{tr("Monitoring", "监控中")}</small>
                </span>
                <b title={symbol}>{monitorName(item, tr)}</b>
              </span>
            </button>
          );
        })}
        {!messages.length && !monitoring.length && (
          <p className="empty">
            {ops.loading
              ? tr("Loading…", "加载中…")
              : !verified ? tr("Signal status unavailable", "暂时无法核实信号状态")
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
