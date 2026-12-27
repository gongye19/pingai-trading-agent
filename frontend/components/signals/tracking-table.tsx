import { changedAgent } from "../../lib/accounts/execution";
import { useState } from "react";
import { command, itemName, type WorkItem } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { ChevronRight, Pause, Play, X } from "lucide-react";
import { CheckTime, Frequency, MonitorState } from "./monitor-meta";
import { useAction, useOps } from "../operations/operations";
import { AccessLink, cannotActivate } from "../accounts/wallet-access";
import "./tracking.css";

export function TrackingTable({ records, focus }: { records: WorkItem[]; focus: string }) {
  const tr = useText();
  return (
    <table className="tracking-table" aria-label={tr("Tracking", "跟踪")}>
      <thead>
        <tr>
          {[
            tr("Condition", "条件"),
            tr("State", "状态"),
            tr("Expires", "到期时间"),
            tr("Last price", "最近价格"),
          ].map((label) => (
            <th key={label} scope="col">
              {label}
            </th>
          ))}
        </tr>
      </thead>
      {records.map((item) => (
        <TrackingRow key={item.id} item={item} focused={focus === "work-" + item.id} />
      ))}
    </table>
  );
}

function TrackingRow({ item, focused }: { item: WorkItem; focused: boolean }) {
  const tr = useText(),
    { events, offline, signing, address, agentId } = useOps(),
    { act, busy, error } = useAction();
  const [open, setOpen] = useState(focused);
  const { spec: s, result: r, state, id } = item,
    active = state === "active",
    relative = s.basis === "utc_open";
  const history = open ? events.filter((e) => e.ref === id && e.kind === item.kind) : [];
  return (
    <tbody id={"work-" + id}>
      <tr className="track-summary" data-open={open} onClick={() => setOpen(!open)}>
        <th scope="row">
          <button
            className="track-condition"
            type="button"
            aria-expanded={open}
            aria-controls={open ? "history-" + id : undefined}
            onClick={(e) => {
              e.stopPropagation();
              setOpen(!open);
            }}
          >
            <ChevronRight size={15} aria-hidden="true" />
            <span>
              {itemName(item)}
              {relative && <span className="track-basis"> {tr("vs UTC open", "较 UTC 开盘")}</span>}
            </span>
          </button>
          {s.side && (
            <small className="track-risk">
              {tr("On trigger", "触发时")} ·{" "}
              {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${s.usd}{" "}
              {s.reduce && tr("· Reduce only", "· 仅减仓")} · Testnet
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
          <small className="track-label">{tr("Last price", "最近价格")}</small>
          <b title={r.source}>{r.price != null ? "$" + r.price : "—"}</b>
          {relative && r.change != null && <small>{Number(r.change).toFixed(2)}%</small>}
          {item.error && <small role="alert">{item.error}</small>}
        </td>
      </tr>
      {open && (
        <tr id={"history-" + id}>
          <td colSpan={4}>
            <div className="tracking-history">
              <div className="track-context">
                {s.interval != null && (
                  <span>
                    <Frequency seconds={s.interval} />
                  </span>
                )}
                <span>
                  {tr("Last check", "最近检查")} · <CheckTime time={r.checkedAt} />
                </span>
                {active && item.due && (
                  <span>
                    {tr("Next", "下次")} · <CheckTime time={item.due} />
                  </span>
                )}
                <span className="track-risk">
                  {tr("Signing required · One order attempt", "需签名 · 仅尝试下单一次")}
                </span>
              </div>

              <div className="track-actions">
                {(active || state === "paused") && (
                  <>
                    <button
                      className="secondary"
                      disabled={
                        busy ||
                        offline ||
                        (!active && cannotActivate(item, address, signing, agentId))
                      }
                      onClick={() => void act(() => command(item, active ? "pause" : "resume"))}
                    >
                      {active ? <Pause size={13} /> : <Play size={13} />}
                      {active ? tr("Pause", "暂停") : tr("Resume", "恢复")}
                    </button>
                    <button
                      className="secondary"
                      disabled={busy || offline}
                      onClick={() => void act(() => command(item, "cancel"))}
                    >
                      <X size={13} /> {tr("Cancel", "取消")}
                    </button>
                  </>
                )}
              </div>
              {(active || state === "paused") &&
                (changedAgent(s, agentId) ? (
                  <small className="track-risk">
                    {tr("Authorization changed · Create a new alert", "授权已变更，请重新创建")}
                  </small>
                ) : !s.account || (address && s.account.toLowerCase() !== address.toLowerCase()) ? (
                  <small className="track-risk">
                    {tr(
                      "Account unverified · Create a new alert",
                      "账户不匹配或未记录，请重新创建",
                    )}
                  </small>
                ) : (
                  <AccessLink need="signing" />
                ))}
              {error && <small role="alert">{error}</small>}
              {history.map((e) => (
                <div key={e.id} className="track-event">
                  <CheckTime time={e.created} />
                  <span>{tr(e.title)}</span>
                </div>
              ))}
            </div>
          </td>
        </tr>
      )}
    </tbody>
  );
}
