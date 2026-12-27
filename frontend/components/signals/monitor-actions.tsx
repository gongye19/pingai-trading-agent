import { useState } from "react";
import { changedAgent } from "../../lib/accounts/execution";
import { command, itemName, type WorkItem } from "../../lib/api/operations";
import { monitorPage } from "../../lib/signals/monitors";
import { AccessLink, cannotActivate } from "../accounts/wallet-access";
import { useAction, useOps } from "../operations/operations";
import { useText } from "../shared/language";
import { OrderTerms } from "./monitor-meta";

// Bind the second click to what was reviewed, even if polling updates the open sheet.
export function MonitorActions({
  item,
  close,
  chat = false,
}: {
  item: WorkItem;
  close?: () => void;
  chat?: boolean;
}) {
  const tr = useText(),
    { signing, address, agentId, offline, loading } = useOps(),
    { act, busy, error } = useAction();
  const [review, setReview] = useState<WorkItem>();
  const [deleted, setDeleted] = useState(false);
  const page = monitorPage(item);
  if (!page) return null;
  const tracking = page === "tracking",
    active = item.state === "active",
    live = active || item.state === "paused",
    s = item.spec;
  const category = tracking ? tr("Tracking", "带单跟踪") : tr("Signal", "信号");
  const disabled = offline || busy || loading;
  const changed =
    review &&
    (review.id !== item.id ||
      review.revision !== item.revision ||
      review.kind !== item.kind ||
      monitorPage(review) !== page);
  if (deleted) return <small role="status">{tr("Task deleted", "已删除任务")}</small>;
  return (
    <div className={chat ? "chat-delete" : "monitor-footer"}>
      {error && <small role="alert">{error}</small>}
      {review ? (
        <>
          <div role="alert" className="delete-warning">
            <strong>
              {category} · {itemName(review)}
              {review.spec.basis === "utc_open" && tr(" vs UTC open", " · 较 UTC 开盘")}
              {tracking && (
                <>
                  {" "}
                  · <OrderTerms spec={review.spec} />
                </>
              )}
            </strong>
            <small>ID · {review.id}</small>
            {changed
              ? tr("Task changed. Review it again.", "任务已变更，请重新核对。")
              : tr(
                  "Stop and delete only this task? Existing exchange orders will not be cancelled.",
                  "仅停止并删除此任务？不会撤销交易所已有委托。",
                )}
          </div>
          <div className="actions">
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => setReview(undefined)}
            >
              {tr("Keep task", "保留任务")}
            </button>
            <button
              type="button"
              className="secondary delete-task"
              disabled={disabled || changed}
              onClick={() =>
                void act(async () => {
                  const result = await command(review, "delete");
                  if (result.id !== review.id || result.state !== "deleted") throw new Error();
                  setDeleted(true);
                  close?.();
                })
              }
            >
              {tr("Confirm deletion", "确认删除")}
            </button>
          </div>
        </>
      ) : (
        <>
          {!chat &&
            live &&
            tracking &&
            (changedAgent(s, agentId) ? (
              <small>
                {tr("Authorization changed · Create a new alert", "授权已变更，请重新创建")}
              </small>
            ) : !s.account || (address && s.account.toLowerCase() !== address.toLowerCase()) ? (
              <small>
                {tr("Account unverified · Create a new alert", "账户不匹配或未记录，请重新创建")}
              </small>
            ) : (
              <AccessLink need="signing" />
            ))}
          <div className="actions">
            {!chat && live && (
              <>
                {item.kind === "task" && active && (
                  <button
                    type="button"
                    className="subtle"
                    disabled={disabled}
                    onClick={() => void act(() => command(item, "run"))}
                  >
                    {tr("Run now", "立即运行")}
                  </button>
                )}
                <button
                  type="button"
                  className="secondary"
                  disabled={
                    disabled || (!active && cannotActivate(item, address, signing, agentId))
                  }
                  onClick={() => void act(() => command(item, active ? "pause" : "resume"))}
                >
                  {active ? tr("Pause", "暂停") : tr("Resume", "恢复")}
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={disabled}
                  onClick={() => void act(() => command(item, "cancel"))}
                >
                  {tr("Cancel", "取消")}
                </button>
              </>
            )}
            <button
              type="button"
              className="secondary delete-task"
              disabled={disabled}
              onClick={() => setReview(item)}
            >
              {chat
                ? tracking
                  ? tr("Delete tracking task", "删除带单跟踪")
                  : tr("Delete signal", "删除信号")
                : tr("Delete", "删除")}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
