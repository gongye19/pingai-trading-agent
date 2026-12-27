import { useState } from "react";
import { command, type WorkItem } from "../lib/operations";
import { AlertHistory } from "./alert-history";
import { useText } from "./language";
import { useAction, useOps, workStates } from "./operations";
import "./tracking.css";

function stamp(time?: string) {
  return time ? (
    <time dateTime={time}>
      {new Date(time).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" })}
    </time>
  ) : (
    "—"
  );
}

export function TrackingTable({ records }: { records: WorkItem[] }) {
  const tr = useText();
  return (
    <table className="tracking-table" aria-label={tr("Tracking", "跟踪")}>
      <thead>
        <tr>
          {[
            tr("Condition", "条件"),
            tr("State", "状态"),
            tr("Expires", "到期时间"),
            tr("Last check", "最近检查"),
            tr("Actions", "操作"),
          ].map((label) => (
            <th key={label} scope="col">
              {label}
            </th>
          ))}
        </tr>
      </thead>
      {records.map((item) => (
        <TrackingRow key={item.id} item={item} />
      ))}
    </table>
  );
}

function TrackingRow({ item }: { item: WorkItem }) {
  const tr = useText(),
    { events, offline } = useOps(),
    { act, busy, error } = useAction();
  const [open, setOpen] = useState(false);
  const { spec: s, result: r, state, id } = item,
    active = state === "active",
    above = s.direction === "above";
  const history = events.filter((e) => e.ref === id);
  return (
    <tbody id={"work-" + id}>
      <tr>
        <th scope="row">
          {s.symbol} {above ? "≥" : "≤"}{" "}
          {s.basis === "utc_open" ? (above ? "+" : "−") + s.threshold + "%" : "$" + s.threshold}
          <small>
            {s.basis === "utc_open" && tr("UTC open · ", "相对 UTC 开盘 · ")}
            {s.interval != null && tr("Every " + s.interval + "s", "每 " + s.interval + " 秒")}
          </small>
          {s.side && (
            <small>
              {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${s.usd}{" "}
              {s.reduce && tr("· Reduce only", "· 仅减仓")} ·{" "}
              {tr("One Testnet attempt with signing", "需要签名，仅尝试一次 Testnet 下单")}
            </small>
          )}
        </th>
        <td>
          <span className="track-state" data-state={state}>
            {active
              ? tr("Running", "运行中")
              : workStates[state]
                ? tr(...workStates[state])
                : state}
          </span>
        </td>
        <td>
          <small className="track-label">{tr("Expires", "到期时间")}</small>
          {stamp(r.expiresAt)}
        </td>
        <td>
          <small className="track-label">{tr("Last check", "最近检查")}</small>
          {r.price ? (
            <b>
              ${r.price} {r.change != null && Number(r.change).toFixed(2) + "%"}
            </b>
          ) : (
            "—"
          )}
          <small>
            {r.source} {stamp(r.checkedAt)}
          </small>
          {item.error && <small role="alert">{item.error}</small>}
        </td>
        <td>
          <div className="track-actions">
            {(active || state === "paused") && (
              <>
                <button
                  className="secondary"
                  disabled={busy || offline}
                  onClick={() => void act(() => command(item, active ? "pause" : "resume"))}
                >
                  {active ? tr("Pause", "暂停") : tr("Resume", "恢复")}
                </button>
                <button
                  className="subtle"
                  disabled={busy || offline}
                  onClick={() => void act(() => command(item, "cancel"))}
                >
                  {tr("Cancel", "取消")}
                </button>
              </>
            )}
            <button
              className="subtle"
              aria-expanded={open}
              aria-controls={"history-" + id}
              onClick={() => setOpen(!open)}
            >
              {tr("History", "历史")}
            </button>
          </div>
          {active && (
            <small>
              {tr("Next check", "下次检查")} {stamp(item.due)}
            </small>
          )}
          {error && <small role="alert">{error}</small>}
        </td>
      </tr>
      {open && (
        <tr id={"history-" + id}>
          <td colSpan={5}>
            <div className="tracking-history">
              {history.length ? (
                history.map((e) => (
                  <div key={e.id}>
                    {stamp(e.created)} · {e.title}
                  </div>
                ))
              ) : (
                <small>{tr("No recent events", "暂无近期事件")}</small>
              )}
              <AlertHistory item={item} />
            </div>
          </td>
        </tr>
      )}
    </tbody>
  );
}
