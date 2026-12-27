import { useRef, useState } from "react";
import {
  alertQuestion,
  baseQuantity,
  changesMargin,
  durationLabel,
  initialInputs,
  usableQuote,
  type AlertForm,
  type OrderInputs,
} from "../../lib/chat/alert-form";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import "./alert-form.css";

export function AlertEditor({
  form,
  disabled,
  send,
}: {
  form: AlertForm;
  disabled: boolean;
  send: (text: string) => boolean;
}) {
  const tr = useText();
  const { researchOnly, offline } = useOps();
  const [values, set] = useState(() => initialInputs(form));
  const submitted = useRef(false);
  if (researchOnly) return null;
  const direction = form.direction === "above" ? "≥" : form.direction === "below" ? "≤" : "·";
  if (!usableQuote(form))
    return (
      <p role="alert">
        {typeof form.symbol === "string" && typeof form.threshold === "number" && (
          <strong>
            {form.symbol} {direction} ${form.threshold} ·{" "}
          </strong>
        )}
        {tr(
          "Price unavailable or condition already met. Ask for a fresh quote before review.",
          "行情不可用或已触价，请重新核价后再复核。",
        )}
      </p>
    );
  const reduce = form.reduce ?? form.side === "sell";
  const base = form.symbol.split(":").at(-1);
  const unit = values.unit;
  const question = alertQuestion(form, values, tr);
  const paired = changesMargin(form, values);
  const complete =
    unit &&
    values.size &&
    (unit !== "contracts" || values.perContract) &&
    (reduce || !paired || (values.margin && values.leverage));
  const field = (key: keyof OrderInputs) => ({
    name: key,
    value: values[key],
    required: key === "margin" || key === "leverage" ? paired : true,
    onChange: (event: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => {
      const value = event.target.value;
      set((prev) => ({
        ...prev,
        [key]: value,
        ...(key === "unit" ? { size: "", perContract: "" } : {}),
      }));
    },
  });
  return (
    <form
      className="alert-editor card"
      aria-label={tr("Conditional order details", "条件单参数")}
      onSubmit={(event) => {
        event.preventDefault();
        if (disabled || offline || submitted.current || !question) return;
        submitted.current = true;
        if (!send(question)) submitted.current = false;
      }}
    >
      <div className="alert-heading">
        <strong>
          {form.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} {form.symbol} {direction} $
          {form.threshold}
        </strong>
        <span>
          Testnet · {tr("Mid price", "中间价")} ${form.price}
        </span>
      </div>
      <div className="alert-inputs">
        <label>
          {tr("Size unit", "委托单位")}
          <select {...field("unit")}>
            <option value="" disabled>
              {tr("Choose a unit", "选择单位")}
            </option>
            <option value="quantity">
              {tr("Base quantity", "基础资产数量")} · {base}
            </option>
            <option value="contracts">{tr("Contracts", "合约张数")}</option>
            <option value="usd">{tr("USD notional", "美元名义金额")}</option>
          </select>
        </label>
        <label>
          {unit === "usd"
            ? tr("Notional (USD)", "名义金额（美元）")
            : unit === "contracts"
              ? tr("Contract count", "合约张数")
              : tr("Quantity", "数量") + (unit ? " · " + base : "")}
          <input
            {...field("size")}
            inputMode="decimal"
            disabled={!unit}
            maxLength={21}
            autoComplete="off"
          />
        </label>
        {unit === "contracts" && (
          <>
            <label>
              {tr("Base units per contract", "每张基础资产数量")} · {base}
              <input
                {...field("perContract")}
                inputMode="decimal"
                maxLength={21}
                autoComplete="off"
              />
            </label>
            <label>
              {tr("Total base quantity", "实际基础资产总量")}
              <output>
                {baseQuantity(values) ?? "—"} {base}
              </output>
            </label>
          </>
        )}
        {reduce ? (
          <span>{tr("Reduce only · Leverage unchanged", "仅减仓 · 不调整杠杆")}</span>
        ) : (
          <>
            <label>
              {tr("Margin mode", "保证金模式")}
              <select {...field("margin")}>
                <option value="">
                  {paired
                    ? tr("Choose margin", "选择仓位模式")
                    : tr("Keep current", "沿用当前设置")}
                </option>
                <option value="isolated">{tr("Isolated", "逐仓")}</option>
                <option value="cross">{tr("Cross", "全仓")}</option>
              </select>
            </label>
            <label>
              {tr("Leverage", "杠杆倍数")}
              <input
                {...field("leverage")}
                inputMode="numeric"
                placeholder={paired ? "1–50×" : tr("Keep current", "沿用当前设置")}
                maxLength={2}
                autoComplete="off"
              />
            </label>
          </>
        )}
        <label>
          {tr("Check every (seconds)", "检查间隔（秒）")}
          <input {...field("interval")} inputMode="numeric" maxLength={6} />
        </label>
        <label>
          {tr("Duration", "有效期")}
          <select {...field("lasts")}>
            {(["today", "24h", "7d", "30d"] as const).map((v) => (
              <option key={v} value={v}>
                {durationLabel(v, tr)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {paired && !reduce && (!values.margin || !values.leverage) && (
        <small role="status">
          {tr(
            "Choose both leverage and margin mode to change them.",
            "如需调整，请同时填写杠杆和保证金模式。",
          )}
        </small>
      )}
      {complete && !question && (
        <small role="alert">
          {tr(
            "Check the size, leverage (1–50×) and interval (60–604800 seconds).",
            "请核对委托数量或金额、杠杆（1–50 倍）及间隔（60–604800 秒）。",
          )}
        </small>
      )}
      <small>
        {offline
          ? tr("Offline. Reconnect before review.", "当前离线，恢复连接后才能复核。")
          : tr(
              "Review only. Tracking starts after approval. No order now.",
              "仅提交复核，批准后才开始跟踪，不立即下单。",
            )}
      </small>
      <button className="primary" type="submit" disabled={disabled || offline || !question}>
        {tr("Review conditions", "提交条件复核")}
      </button>
    </form>
  );
}
