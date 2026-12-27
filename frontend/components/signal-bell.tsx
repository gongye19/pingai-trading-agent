import { useOps } from "./operations";
import { research } from "../lib/research";
import type { WorkEvent } from "../lib/operations";
import { Bell, CheckCheck, ChartNoAxesCombined, ClipboardCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Item } from "../lib/demo";
import type { Studio } from "../lib/studio";
import { useText, useTime } from "./language";
import { browserDeliveries, notifications, signalTarget, userSignal } from "../lib/signal-inbox";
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
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  async function seen(e?: WorkEvent) {
    if (saving) return;
    setFailed(false);
    if (ops.enabled && (e ? e.unread : ops.unread)) {
      setSaving(true);
      try {
        await research("read", "POST", { id: e?.id });
        await ops.refresh();
      } catch {
        setFailed(true);
        return;
      } finally {
        setSaving(false);
      }
    }
    if (e) {
      toggle(false);
      openRemote(e);
    } else read();
  }
  const tr = useText(),
    time = useTime();
  const [open, toggle] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const { messages, now } = useSignalMessages(data.jobs, data.signals, asOf);
  const events = browserDeliveries(data.events);
  const unread = ops.unread + events.filter((e) => !e.seen).length;
  const ids = new Set(events.map((e) => e.id));
  const missing = messages
    .filter((m) => userSignal(m.ref) && !m.key.includes("-sample-") && !ids.has("feed:" + m.key))
    .map((m): Item => ({
      id: "feed:" + m.key,
      signalRef: m.ref,
      title: m.title,
      detail: m.detail,
      area: "Signals",
      kind: "signal",
      actor: "system",
      seen: m.time < asOf,
      time: new Date(m.time).toISOString(),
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
  const list = open ? notifications(ops.events, [...events, ...missing]) : [];
  return (
    <div className="signal-bell" ref={area}>
      <button
        ref={trigger}
        className="icon-btn"
        aria-label={tr("Notifications", "通知")}
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <Bell />
        {!!unread && <i />}
      </button>
      {open && (
        <section className="signal-pop" aria-label={tr("Notifications", "通知")}>
          <div className="line">
            <h2>
              {tr("Notifications", "通知")}
              {!!unread && <span>{unread}</span>}
            </h2>
            <button className="subtle" disabled={!unread || saving} onClick={() => void seen()}>
              <CheckCheck size={15} />
              {tr("Mark all as read", "全部标为已读")}
            </button>
          </div>
          {failed && (
            <p role="alert">{tr("Could not mark as read. Try again.", "标记已读失败，请重试。")}</p>
          )}
          {ops.offline && (
            <p role="alert">
              {tr("Sync interrupted. Data may be stale.", "同步中断，数据可能已过期。")}
            </p>
          )}
          <div className="delivery-list">
            {list.map((entry) => {
              if ("remote" in entry) {
                const e = entry.remote;
                return (
                  <button
                    key={e.id}
                    className="delivery"
                    data-unread={e.unread}
                    disabled={saving}
                    onClick={() => void seen(e)}
                  >
                    <span className="delivery-icon">
                      <Bell size={16} />
                    </span>
                    <span>
                      <small>{tr(e.kind)}</small>
                      <b>{tr(e.title)}</b>
                    </span>
                    <time title={time(e.created)}>{time(e.created, true)}</time>
                  </button>
                );
              }
              const e = entry.item;
              const target = signalTarget(e, data.jobs, data.signals);
              const price = target?.tab === "alerts";
              const task = data.jobs.find((j) => j.id === e.signalRef);
              return (
                <button
                  key={e.id}
                  className="delivery"
                  disabled={saving}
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
                      {tr("Browser preview", "浏览器预览")} ·{" "}
                      {price
                        ? tr("Price alert", "价格提醒")
                        : target?.run
                          ? tr("Task completed", "任务已完成")
                          : tr("Task update", "任务更新")}
                      {task && " · " + tr(task.title)}
                    </small>
                    <b>{tr(e.title)}</b>
                  </span>
                  <time title={time(e.time)}>{time(e.time, true)}</time>
                </button>
              );
            })}
            {!ops.offline && !list.length && (
              <p className="empty">
                {ops.loading
                  ? tr("Loading…", "正在加载…")
                  : tr("No notifications yet.", "暂无通知。")}
              </p>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
