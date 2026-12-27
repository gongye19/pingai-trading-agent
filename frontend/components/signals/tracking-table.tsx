import { TrackReceipt } from "./track-receipt";
import { monitorName } from "../../lib/signals/monitors";
import type { WorkItem } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { CheckTime, MonitorState, OrderTerms, Schedule } from "./monitor-meta";
import "./tracking.css";

export function TrackingTable({
  records,
  open,
}: {
  records: WorkItem[];
  open: (item: WorkItem) => void;
}) {
  const tr = useText();
  return (
    <div className="monitor-list">
      <table className="tracking-table" aria-label={tr("Tracking", "跟踪")}>
        <thead>
          <tr>
            {[
              tr("Track name", "跟踪名称"),
              tr("On trigger · Testnet", "触发后 · Testnet"),
              tr("Status", "状态"),
              tr("Execution status", "执行状态"),
              tr("Frequency", "频率"),
              tr("Last price", "最近价格"),
              tr("Last check", "最近检查"),
              tr("Expires", "到期时间"),
            ].map((label) => (
              <th key={label} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {records.map((item) => {
            const { spec, result: r } = item;
            return (
              <tr key={item.id} onClick={() => open(item)}>
                <th scope="row">
                  <button
                    id={"work-" + item.id}
                    className="track-condition"
                    type="button"
                    aria-haspopup="dialog"
                  >
                    {monitorName(item, tr)}
                  </button>
                  {item.error && <small role="alert">{item.error}</small>}
                </th>
                <td>
                  <OrderTerms spec={spec} />
                </td>
                <td>
                  <MonitorState state={item.state} />
                </td>
                <td>
                  <TrackReceipt item={item} />
                </td>
                <td>
                  <Schedule spec={spec} />
                </td>
                <td title={r.source}>
                  {r.price != null ? "$" + r.price : "—"}
                  {r.change != null && <small>{r.change}%</small>}
                </td>
                <td>
                  <CheckTime time={r.checkedAt} />
                </td>
                <td>
                  <CheckTime time={r.expiresAt} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
