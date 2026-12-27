import { useState } from "react";
import { replayAlert, type AlertReplay, type WorkItem } from "../../lib/api/operations";
import { useText } from "../shared/language";

export function AlertHistory({ item }: { item: WorkItem }) {
  const tr = useText();
  const [result, set] = useState<AlertReplay | "loading" | "failed">();
  if (item.kind !== "alert" || item.spec.basis !== "utc_open") return null;
  const loading = result === "loading";
  async function load() {
    if (loading) return;
    set("loading");
    try {
      set(await replayAlert(item.id));
    } catch {
      set("failed");
    }
  }
  return (
    <div className="alert-history">
      <strong>{tr("30-day historical simulation", "近 30 天历史模拟")}</strong>
      <small>
        {tr(
          "Read only. No orders or changes to authorization.",
          "只读模拟，不下单，不改变授权或有效期。",
        )}
      </small>
      <button type="button" className="secondary" aria-disabled={loading} onClick={load}>
        {loading
          ? tr("Loading history…", "加载历史数据中…")
          : result === "failed"
            ? tr("Retry simulation", "重试模拟")
            : result
              ? tr("Refresh simulation", "刷新模拟")
              : tr("View simulation", "查看模拟")}
      </button>
      <div aria-live="polite" aria-busy={loading}>
        {result === "failed" && (
          <p role="alert">{tr("History unavailable. Try again.", "历史数据暂不可用，请重试。")}</p>
        )}
        {result && typeof result === "object" && <ReplayResult data={result} />}
      </div>
    </div>
  );
}

function ReplayResult({ data }: { data: AlertReplay }) {
  const tr = useText();
  const assumptions = data.assumption
    .replace(
      "Simulation only. One touch per UTC day. Incomplete days excluded.",
      "仅模拟，每个 UTC 日最多计一次触及，排除数据不完整的日期。",
    )
    .replace(
      "Fixed USD size at the threshold, or at a 4h open that gapped past it. Exit at the UTC close. No fees, funding or slippage.",
      "按固定美元金额在阈值处入场。若 4 小时 K 线跳空越过阈值，则按该根 K 线开盘价入场。于 UTC 当日收盘退出，不计手续费、资金费或滑点。",
    )
    .replace(
      "Touches only. A reduce-only order needs a real position, so no P&L.",
      "仅统计触及次数。仅减仓订单需要实际持仓，因此不计算盈亏。",
    );
  return (
    <div className="replay-result">
      <small>
        {data.start} – {data.end} UTC · {data.source}
      </small>
      <b>
        {data.validDays
          ? tr("Days triggered", "触及天数") + " " + data.hits + " / " + data.validDays
          : tr("No complete days to evaluate", "没有可评估的完整日线数据")}
      </b>
      {data.missingDays > 0 && (
        <p>
          {tr("Incomplete days excluded", "已排除数据不完整的天数")} · {data.missingDays}
          {" · "}
          {tr("30-day P&L unavailable", "无法计算完整 30 天盈亏")}
        </p>
      )}
      {data.net != null && !data.missingDays && (
        <b>
          {tr("Simulated P&L", "模拟盈亏")} {data.net} USD
        </b>
      )}
      <small>
        {tr("Assumptions", "模拟假设")} · {tr(data.assumption, assumptions)}
      </small>
      {!!data.entries.length && (
        <details>
          <summary>
            {tr("Trigger details", "触及明细")} · {data.entries.length}
          </summary>
          <ul>
            {data.entries.map((entry) => (
              <li key={entry.date}>
                <time dateTime={entry.date}>{entry.date}</time>
                <div>
                  {tr("Touch price", "触及价")} {entry.price} · {tr("Close", "收盘")} {entry.close}
                  {entry.net != null &&
                    " · " + tr("Simulated P&L", "模拟盈亏") + " " + entry.net + " USD"}
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
