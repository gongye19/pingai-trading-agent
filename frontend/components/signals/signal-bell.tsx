import { delivery } from "./notification";
import { useOps } from "../operations/operations";
import { research } from "../../lib/api/research";
import type { WorkEvent } from "../../lib/api/operations";
import { Bell, CheckCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useText, useTime } from "../shared/language";

type Props = {
  openRemote: (e: WorkEvent) => void;
  open: boolean;
  toggle: (value: boolean) => void;
};
export function SignalBell({ open, toggle, openRemote }: Props) {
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
      trigger.current?.focus({ preventScroll: true });
      toggle(false);
      openRemote(e);
    }
  }
  const tr = useText(),
    time = useTime();

  const area = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const { unread } = ops;
  useEffect(() => {
    if (!open) return;
    trigger.current?.focus({ preventScroll: true });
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
  }, [open, toggle]);
  const list = ops.notifications;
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
            <button
              className="subtle"
              disabled={!unread || saving || ops.offline}
              onClick={() => void seen()}
            >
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
              <button className="subtle" onClick={() => void ops.refresh()}>
                {tr("Retry", "重试")}
              </button>
            </p>
          )}
          <div className="delivery-list">
            {list.map((e) => {
              const { Icon, label, title } = delivery(e, ops.items, tr, ops.trades);
              return (
                <button
                  key={e.id}
                  className="delivery"
                  data-unread={e.unread}
                  disabled={saving}
                  onClick={() => void seen(e)}
                >
                  <span className="delivery-icon">
                    <Icon size={16} />
                  </span>
                  <span>
                    <small>
                      {label}
                      {e.unread && <span className="sr-only"> · {tr("Unread", "未读")}</span>}
                    </small>
                    <b>{title}</b>
                  </span>
                  <time dateTime={e.created} title={time(e.created)}>
                    {time(e.created, true)}
                  </time>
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
