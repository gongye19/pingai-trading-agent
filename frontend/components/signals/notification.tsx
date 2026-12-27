import { eventOrderSize } from "../../lib/signals/conditional-order";
import {
  AlertCircle,
  Bell,
  ChartNoAxesCombined,
  Crosshair,
  FlaskConical,
  Layers,
  Lightbulb,
  Newspaper,
  Wallet,
} from "lucide-react";
import type { Trade, WorkEvent, WorkItem } from "../../lib/api/operations";
import { receiptState } from "../../lib/accounts/execution";
import { notificationKind, signalLabel } from "../../lib/signals/monitors";
import { Sheet } from "../workspace/panels";
import { useText, useTime } from "../shared/language";
import { useOps, verdicts } from "../operations/operations";
import { ReportLinks } from "./signal-card";

export function delivery(
  event: WorkEvent,
  items: WorkItem[],
  tr: ReturnType<typeof useText>,
  trades?: Trade[],
) {
  const d = event.detail,
    category = notificationKind(items, event);
  const item = items.find((i) => i.kind === event.kind && i.id === event.ref);
  const labels = {
    report: [Newspaper, tr("Research report", "研究报告")],
    signal: [ChartNoAxesCombined, tr("Price alert", "价格提醒")],
    tracking: [Crosshair, tr("Conditional order", "条件订单")],
    direct: [Wallet, tr("Testnet order", "Testnet 订单")],
    conditional: [Crosshair, tr("Testnet · Conditional order", "Testnet · 条件订单")],
    automatic: [Layers, tr("Testnet · Strategy order", "Testnet · 策略订单")],
    simulation: [Layers, tr("Simulation · No orders", "模拟交易 · 不送单")],
    strategy: [Layers, tr("Strategy", "策略")],
    idea: [Lightbulb, tr("Idea", "想法")],
    backtest: [FlaskConical, tr("Backtest", "回测")],
    other: [Bell, tr("Notification", "通知")],
  } as const;
  const [Icon, label] = labels[category];
  const raw = tr(event.title);
  const market = item && signalLabel(item, raw);
  let title = market?.title ?? raw;
  if (event.kind === "trade" && d.status)
    title = [d.symbol, receiptState(d.status, tr)].filter(Boolean).join(" · ");
  else if (category === "idea" && d.verdict && Object.hasOwn(verdicts, d.verdict)) {
    const topic = event.title
      .replace(/^Idea · /, "")
      .replace(/ · (supported|refuted|mixed|inconclusive)$/, "");
    title = topic + " · " + tr(...verdicts[d.verdict]);
  } else if (category === "backtest" && title.endsWith(" · completed"))
    title = title.slice(0, -9) + tr("Completed", "已完成");
  else if (event.kind === "alert" && title.endsWith(" · tracking expired"))
    title = title.replace(/tracking expired$/, tr("Expired", "已到期"));
  else if (category === "report" && d.items && d.newCount != null)
    title = [
      item?.spec.query ?? event.title.split(" · ")[0],
      tr(
        d.newCount + " new / " + d.items.length + " results",
        d.items.length + " 条结果，新增 " + d.newCount + " 条",
      ),
    ].join(" · ");

  return {
    Icon: d.reason ? AlertCircle : Icon,
    label: [label, market?.market, d.reason && tr("Issue", "异常")].filter(Boolean).join(" · "),
    title: [title, eventOrderSize(event, tr, trades)].filter(Boolean).join(" · "),
  };
}

// An event can outlive its task or order in the recent record window.
// A receipt describes the specific event, not the latest state of the order.
export function NotificationDetail({
  event,
  close,
  open,
}: {
  event: WorkEvent;
  close: () => void;
  open: (kind: string, id: string) => void;
}) {
  const { items, trades } = useOps(),
    tr = useText(),
    time = useTime();
  const { title, label } = delivery(event, items, tr, trades),
    d = event.detail;
  const related = d.alert
    ? "alert"
    : d.strategy || event.kind === "strategy"
      ? "strategy"
      : undefined;
  const target = items.find(
    (i) =>
      i.kind === related && i.id === (d.alert || d.strategy || event.ref) && i.state !== "draft",
  );
  return (
    <Sheet title={label} close={close}>
      <section className="sheet-body stack signal-reports">
        <h3>{title}</h3>
        <time dateTime={event.created}>{time(event.created)}</time>
        {d.reason && d.reason !== event.title && <p role="alert">{tr(d.reason)}</p>}
        {event.kind === "trade" && (
          <>
            <small>
              {tr("Request", "交易请求")} · {event.ref}
            </small>
            {d.twapId && <span>TWAP #{d.twapId}</span>}
            {d.oid != null && (
              <span>
                {tr("Order", "委托")} #{d.oid}
              </span>
            )}
            {Number(d.totalSz) > 0 && (
              <span>
                {tr("Filled size", "已成交数量")} · {d.totalSz} {d.avgPx && " @ " + d.avgPx}
              </span>
            )}
          </>
        )}
        {d.price != null && (
          <span>
            {tr("Price", "价格")} · ${d.price}
          </span>
        )}
        {d.summary && <p>{d.summary}</p>}
        {d.items && <ReportLinks links={d.items} />}
        {d.executionMode === "simulation" &&
          d.changes?.map((c, i) => (
            <div key={i}>
              {c.day} · {tr(c.side)} · ${c.price}
            </div>
          ))}
        {target && (
          <button className="secondary" onClick={() => open(target.kind, target.id)}>
            {target.kind === "alert"
              ? tr("View condition", "查看条件")
              : tr("View strategy", "查看策略")}
          </button>
        )}
        {event.kind === "trade" && (
          <button className="secondary" onClick={() => open("trade", event.ref)}>
            {tr("Trading accounts")}
          </button>
        )}
      </section>
    </Sheet>
  );
}
