import { TrackReceipt } from "./track-receipt";
import { eventOrderSize, triggerNotice } from "../../lib/signals/conditional-order";
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { monitorName, monitorContent, signalLabel, signalStart } from "../../lib/signals/monitors";
import { Sheet } from "../workspace/panels";
import { Clock3, ExternalLink } from "lucide-react";
import { itemName, type LinkItem, type WorkItem } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { MonitorActions } from "./monitor-actions";
import { useOps } from "../operations/operations";
import { CheckTime, Field, MonitorState, OrderTerms, Schedule } from "./monitor-meta";

export function ReportLinks({ links }: { links: LinkItem[] }) {
  const tr = useText();
  if (!links.length) return <small>{tr("No results", "暂无结果")}</small>;
  return (
    <div className="op-links">
      {links.map((link) => (
        <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer">
          {link.title} <ExternalLink size={12} />
        </a>
      ))}
    </div>
  );
}

type Drag = Pick<ButtonHTMLAttributes<HTMLButtonElement>, "onDragStart" | "onDragEnd">;
type Fields = {
  tracking?: boolean;
  content?: string;
  title: string;
  state: string;
  frequency: ReactNode;
  start?: string;
  created?: string;
  expires?: string;
  ongoing?: boolean;
  source?: string;
};
function MonitorFields({
  tracking,
  content,
  title,
  state,
  frequency,
  start,
  created,
  expires,
  ongoing,
  source,
}: Fields) {
  const tr = useText();
  return (
    <>
      <Field label={tracking ? tr("Track name", "跟踪名称") : tr("Signal name", "信号名称")}>
        <strong>{title}</strong>
      </Field>
      {content && <Field label={tr("Content", "内容")}>{content}</Field>}
      <Field label={tr("Status", "状态")}>
        <MonitorState state={state} />
      </Field>
      <Field label={tr("Source", "来源")}>{source || "—"}</Field>
      <Field label={tr("Frequency", "频率")}>{frequency || "—"}</Field>
      <Field label={!start && created ? tr("Created", "创建时间") : tr("Started", "开始时间")}>
        <CheckTime time={start ?? created} />
      </Field>
      <Field label={tr("Expires", "到期时间")}>
        {ongoing && !expires ? tr("No expiry", "长期") : <CheckTime time={expires} />}
      </Field>
    </>
  );
}
export function SignalCard({
  id,
  open,
  drag,
  ...fields
}: Fields & { drag?: Drag; id: string; open: () => void }) {
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      className="card op-card signal-card"
      id={id}
      data-state={fields.state}
      draggable={!!drag}
      {...drag}
      onClick={open}
    >
      <strong title={fields.title}>{fields.title}</strong>
      <span className="signal-summary">
        {fields.source && <span>{fields.source}</span>}
        {fields.frequency && <span><Clock3 size={13} aria-hidden />{fields.frequency}</span>}
        {fields.state !== "active" && fields.state !== "paused" && <MonitorState state={fields.state} />}
      </span>
    </button>
  );
}

export function ServerSignal({
  item,
  open,
  drag,
}: {
  drag?: Drag;
  item: WorkItem;
  open: () => void;
}) {
  const tr = useText();
  const { spec } = item;
  const label = signalLabel(item, itemName(item));
  const price = item.kind === "alert";

  return (
    <SignalCard
      id={"work-" + item.id}
      state={item.state}
      open={open}
      drag={drag}
      title={monitorName(item, tr)}
      source={price ? label.market || item.result.source || spec.source : spec.source}
      frequency={<Schedule spec={spec} />}
    />
  );
}

export function SignalDetails({
  item,
  close,
  highlight,
}: {
  item: WorkItem;
  close: () => void;
  highlight?: number;
}) {
  const tr = useText();
  const { events, notifications, offline } = useOps();
  const tracking = item.kind === "alert" && !!item.spec.side;
  const { spec, result, state, id } = item;
  const active = state === "active";
  const price = item.kind === "alert";
  const history = [
    ...new Map(
      [...events, ...notifications]
        .filter((e) => e.kind === item.kind && e.ref === id)
        .map((e) => [e.id, e]),
    ).values(),
  ].sort((a, b) => b.id - a.id);
  const start = signalStart(item, history);
  const selected = useRef<HTMLElement>(null);
  useEffect(() => {
    selected.current?.scrollIntoView({ block: "nearest" });
  }, [highlight]);
  const reports = history.filter((e) => e.detail.items);
  // The latest report is also stored on the task, even after it leaves the event feed.
  const latest = price ? undefined : (result.items ?? reports[0]?.detail.items);
  return (
    <Sheet
      title={
        tracking
          ? tr("Tracking · Conditional order", "跟踪 · 条件订单")
          : price
            ? tr("Signal · Price alert", "信号 · 价格提醒")
            : tr("Signal · Reports", "信号 · 报告")
      }
      close={close}
    >
      <div className="sheet-body stack signal-reports">
        <MonitorFields
          title={monitorName(item, tr)}
          tracking={tracking}
          content={monitorContent(item, tr)}
          state={state}
          source={
            price
              ? result.source || signalLabel(item, itemName(item)).market || spec.source
              : spec.source
          }
          frequency={<Schedule spec={spec} />}
          start={start}
          created={item.created}
          expires={result.expiresAt}
          ongoing={!price}
        />
        {price && !result.expiresAt && spec.lasts && (
          <Field label={tr("Duration", "有效期")}>
            {spec.lasts === "today" ? tr("End of day (UTC)", "当天结束（UTC）") : spec.lasts}
          </Field>
        )}
        {tracking && (
          <>
            <TrackReceipt item={item} detail />
            <Field label={tr("On trigger · Testnet", "触发后 · Testnet")}>
              <OrderTerms spec={spec} />
            </Field>
            <Field label={tr("Order rules", "下单规则")}>{triggerNotice(spec, tr)}</Field>
          </>
        )}
        {active && (
          <Field label={tr("Next check", "下次检查")}>
            <CheckTime time={item.due} />
          </Field>
        )}
        {item.error && <small role="alert">{item.error}</small>}
        {offline && (
          <small role="alert">
            {tr("Sync interrupted. Data may be stale.", "同步中断，数据可能已过期。")}
          </small>
        )}
        {price ? (
          <>
            <Field label={tr("Last price", "最近价格")}>
              {result.price != null ? "$" + result.price : "—"}
              {result.change != null && " (" + result.change + "%)"}
            </Field>
            <Field label={tr("Last check", "最近检查")}>
              <CheckTime time={result.checkedAt} />
            </Field>
            {!tracking && history.length > 0 && <strong>{tr("History", "历史记录")}</strong>}
            {!tracking &&
              history.map((e) => (
                <section
                  key={e.id}
                  ref={e.id === highlight ? selected : undefined}
                  data-selected={e.id === highlight}
                >
                  <span className="monitor-field">
                    <CheckTime time={e.created} />
                    <span>{[tr(e.title), eventOrderSize(e, tr)].filter(Boolean).join(" · ")}</span>
                  </span>
                </section>
              ))}
          </>
        ) : latest ? (
          <>
            <section
              ref={reports[0]?.id === highlight && highlight != null ? selected : undefined}
              data-selected={highlight != null && reports[0]?.id === highlight}
            >
              <small>
                {tr("Latest", "最新")} {reports[0] && <CheckTime time={reports[0].created} />}{" "}
                {result.newCount != null && " · " + result.newCount + tr(" new", " 条新增")}
              </small>
              <ReportLinks links={latest} />
            </section>
            {reports.slice(1).map((e) => (
              <section
                key={e.id}
                ref={e.id === highlight ? selected : undefined}
                data-selected={e.id === highlight}
              >
                <small>
                  <CheckTime time={e.created} />
                </small>
                <ReportLinks links={e.detail.items!} />
              </section>
            ))}
          </>
        ) : (
          <small>{tr("No reports yet.", "暂无报告。")}</small>
        )}
      </div>
      <MonitorActions item={item} close={close} />
    </Sheet>
  );
}
