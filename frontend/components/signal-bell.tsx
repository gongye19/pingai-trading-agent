import { useOps } from "./operations";
import { research } from "../lib/research";
import type { WorkEvent } from "../lib/operations";
import { Bell, CheckCheck, ChartNoAxesCombined, ClipboardCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Item } from "../lib/demo";
import type { Studio } from "../lib/studio";
import { useText } from "./language";
import { signalTarget } from "../lib/signal-inbox";
import { useSignalMessages } from "./signal-feed";

type Props = {
  openRemote: (e: WorkEvent) => void;
  data: Studio;
  asOf: number;
  arrive: (entries: Item[]) => void;
  read: (item?: Item) => void;
};
export function SignalBell({ data, asOf, arrive, read, openRemote }: Props) {
  const ops = useOps();
  const alerts = ops.events.filter(
    (e) =>
      ["task", "alert", "strategy"].includes(e.kind) && (e.unread || e.detail.items || e.detail.price),
  );
  function seen(e?: WorkEvent) {
    if (ops.enabled)
      void research("read", "POST", { id: e?.id })
        .then(ops.refresh)
        .catch(() => {});
    if (e) {
      toggle(false);
      openRemote(e);
    }
  }
  const tr = useText();
  const [open, toggle] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const { messages, now } = useSignalMessages(data.jobs, data.signals, asOf);
  const events = data.events.filter((e) => e.id.startsWith("feed:"));
  const unread = ops.unread + events.filter((e) => !e.seen).length;
  const ids = new Set(events.map((e) => e.id));
  const missing = messages
    .filter((m) => !m.key.includes("-sample-") && !ids.has("feed:" + m.key))
    .map((m): Item => ({
      id: "feed:" + m.key,
      signalRef: m.ref,
      title: m.title,
      detail: m.detail,
      area: "Signals",
      kind: "signal",
      actor: "system",
      seen: m.time < asOf,
      time: new Date(m.time).toLocaleTimeString("en-GB", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Asia/Hong_Kong",
      }),
    }));
  useEffect(() => {
    const fresh = missing.filter((e) => !e.seen);
    if (fresh.length) arrive(fresh);
  }, [now, asOf, data.jobs, data.signals]);
  useEffect(() => {
    if (!open) return;
    function outside(e: Event) {
      if (!area.current?.contains(e.target as Node)) toggle(false);
    }
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") {
        toggle(false);
        trigger.current?.focus();
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  const list = [...events, ...missing.filter((e) => e.seen)];
  return (
    <div className="signal-bell" ref={area}>
      <button
        ref={trigger}
        className="icon-btn"
        aria-label={tr("Signal notifications", "信号通知")}
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <Bell />
        {!!unread && <i />}
      </button>
      {open && (
        <section className="signal-pop" aria-label={tr("Signal updates", "信号消息")}>
          <div className="line">
            <h2>
              {tr("Notifications", "通知")}
              {!!unread && <span>{unread}</span>}
            </h2>
            <button
              className="subtle"
              disabled={!unread}
              onClick={() => {
                read();
                seen();
              }}
            >
              <CheckCheck size={15} />
              {tr("Mark all as read", "全部标为已读")}
            </button>
          </div>
          <div className="delivery-list">
            {alerts.map((e) => (
              <button key={e.id} className="delivery" data-unread={e.unread} onClick={() => seen(e)}>
                <span className="delivery-icon">
                  <Bell size={16} />
                </span>
                <span>
                  <small>{tr(e.kind)}</small>
                  <b>{e.title}</b>
                </span>
                <time>{new Date(e.created).toLocaleTimeString()}</time>
              </button>
            ))}
            {list.map((e) => {
              const target = signalTarget(e, data.jobs, data.signals);
              const price = target?.tab === "alerts";
              const task = data.jobs.find((j) => j.id === e.signalRef);
              return (
                <button
                  key={e.id}
                  className="delivery"
                  data-unread={!e.seen}
                  onClick={() => {
                    toggle(false);
                    read(e);
                  }}
                >
                  <span className="delivery-icon">
                    {price ? <ChartNoAxesCombined size={16} /> : <ClipboardCheck size={16} />}
                  </span>
                  <span>
                    <small>
                      {price
                        ? tr("Price alert", "价格提醒")
                        : target?.run
                          ? tr("Task completed", "任务已完成")
                          : tr("Task update", "任务更新")}
                      {task && " · " + tr(task.title)}
                    </small>
                    <b>{tr(e.title)}</b>
                  </span>
                  <time title={tr(e.time)}>
                    {e.time.match(/(\d{1,2}:\d{2}(?: [AP]M)?)/)?.[1] ?? tr(e.time)}
                  </time>
                </button>
              );
            })}
            {!alerts.length && !list.length && (
              <p className="empty">{tr("No signal updates yet.", "暂无信号通知。")}</p>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
