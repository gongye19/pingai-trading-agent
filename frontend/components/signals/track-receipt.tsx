import { receiptState } from "../../lib/accounts/execution";
import type { WorkItem } from "../../lib/api/operations";
import { noOrderYet, trackingExecution } from "../../lib/signals/conditional-order";
import { useText } from "../shared/language";
import { Field } from "./monitor-meta";

export function TrackReceipt({ item, detail = false }: { item: WorkItem; detail?: boolean }) {
  const tr = useText();
  const order = trackingExecution(item);
  const status = order
    ? receiptState(order.state, tr)
    : noOrderYet(item)
      ? tr("Not executed", "未执行")
      : tr("No receipt", "暂无回执");
  if (!detail)
    return (
      <span className="track-receipt" data-state={order?.state}>
        {status}
        {order?.filledSize && (
          <small>
            {tr("Filled ", "成交 ")}
            {order.filledSize}
          </small>
        )}
      </span>
    );
  return (
    <>
      <Field label={tr("Execution status", "执行状态")}>{status}</Field>
      {order && (
        <>
          {order.filledSize && (
            <Field label={tr("Filled size", "已成交数量")}>
              {order.filledSize} {item.spec.symbol}
            </Field>
          )}
          {order.average && (
            <Field label={tr("Average price", "成交均价")}>{"$" + order.average}</Field>
          )}
          {order.oid != null && <Field label={tr("Order ID", "订单号")}>{order.oid}</Field>}
          <Field label={tr("Request ID", "交易请求编号")}>{order.id}</Field>
          {order.reason && <Field label={tr("Reason", "原因")}>{order.reason}</Field>}
        </>
      )}
    </>
  );
}
