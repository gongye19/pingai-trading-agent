import { useState } from "react";
import { command, type WorkItem } from "../lib/operations";
import { AlertHistory } from "./alert-history";
import { useText } from "./language";
import { ChevronDown, Pause, Play } from "lucide-react";
import { CheckTime, Frequency, MonitorState } from "./monitor-meta";
import { useAction, useOps } from "./operations";
import "./tracking.css";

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
          <span className="track-condition">
            {s.symbol} {above ? "≥" : "≤"}{" "}
            {s.basis === "utc_open" ? (above ? "+" : "−") + s.threshold + "%" : "$" + s.threshold}
          </span>
          <small className="track-frequency">
            {s.basis === "utc_open" && tr("UTC open", "相对 UTC 开盘")}
            {s.basis === "utc_open" && s.interval != null && " · "}
            {s.interval != null && <Frequency seconds={s.interval} />}
          </small>
          {s.side && (
            <small className="track-risk">
              {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${s.usd}{" "}
              {s.reduce && tr("· Reduce only", "· 仅减仓")} ·{" "}
              {tr("Testnet · One attempt if signing is enabled", "需签名，仅尝试一次 Testnet 下单")}
            </small>
          )}
        </th>
        <td>
          <MonitorState state={state} />
        </td>
        <td>
          <small className="track-label">{tr("Expires", "到期时间")}</small>
          <CheckTime time={r.expiresAt} />
        </td>
        <td>
          <small className="track-label">{tr("Last check", "最近检查")}</small>
          {r.price ? (
            <b>
              ${r.price} {r.change != null && Number(r.change).toFixed(2) + "%"}
            </b>
          ) : null}
          <small>{r.checkedAt ? <CheckTime time={r.checkedAt} /> : r.source || "—"}</small>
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
                  {active ? <Pause size={13} /> : <Play size={13} />}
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
              {tr("History", "历史")} <ChevronDown size={13} />
            </button>
          </div>
          {error && <small role="alert">{error}</small>}
        </td>
      </tr>
      {open && (
        <tr id={"history-" + id}>
          <td colSpan={5}>
            <div className="tracking-history">
              <div className="track-context">
                {active && (
                  <span>
                    {tr("Next check", "下次检查")} · <CheckTime time={item.due} />
                  </span>
                )}
                {r.source && r.checkedAt && (
                  <span>
                    {tr("Source", "来源")} · {r.source}
                  </span>
                )}
              </div>
              {history.length ? (
                history.map((e) => (
                  <div key={e.id}>
                    <CheckTime time={e.created} /> · {e.title}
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
