import { useRef, useState } from "react";
import {
  alertQuestion,
  alertChecks,
  durationLabel,
  initialInputs,
  intervalLabel,
  usableQuote,
  type AlertForm,
  type OrderInputs,
} from "../../lib/chat/alert-form";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import { ParameterSummary } from "../shared/parameter-summary";
import "./alert-form.css";

export function AlertEditor({
  form,
  answer,
  disabled,
  send,
}: {
  form: AlertForm;
  answer: string;
  disabled: boolean;
  send: (text: string) => boolean;
}) {
  const tr = useText();
  const { researchOnly, offline } = useOps();
  const [values, set] = useState(() => initialInputs(form, answer));
  const submitted = useRef(false);
  if (researchOnly || !form.side || form.threshold == null || form.missing?.includes("reduce"))
    return null;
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
  const { reduce, paired, qty, usd, intervalValid, marginValid } = alertChecks(form, values);
  const base = form.symbol.split(":").at(-1);
  const unit = values.unit;
  const question = alertQuestion(form, values, tr);
  const position = reduce
    ? tr("Reduce only", "仅减仓")
    : paired
      ? values.leverage +
        "× " +
        (values.margin === "cross" ? tr("Cross", "全仓") : tr("Isolated", "逐仓"))
      : tr("Keep current", "沿用当前");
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
          {form.reduce === false &&
            (form.side === "buy" ? tr(" · Open long", " · 开多") : tr(" · Open short", " · 开空"))}
        </strong>
        <span>
          Testnet · {tr("Mid price", "中间价")} ${form.price}
        </span>
      </div>
      <div className="alert-size">
        <label>
          {unit === "usd"
            ? tr("Order notional", "委托金额")
            : unit === "contracts"
              ? tr("Contract count", "合约张数")
              : tr("Quantity", "数量") + " · " + base}
          <input {...field("size")} inputMode="decimal" maxLength={21} autoComplete="off" />
        </label>
        <label>
          {tr("Unit", "单位")}
          <select {...field("unit")}>
            <option value="usd">{tr("USD", "美元 USD")}</option>
            <option value="quantity">{base}</option>
            <option value="contracts">{tr("Contracts", "合约张数")}</option>
          </select>
        </label>
      </div>
      <div className="alert-inputs" hidden={unit !== "contracts"}>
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
                {qty ?? "—"} {base}
              </output>
            </label>
          </>
        )}
      </div>
      {!qty && !usd && values.size && (unit !== "contracts" || values.perContract) && (
        <span role="alert">
          {unit === "usd"
            ? tr("Check the USD amount (up to two decimals).", "请核对美元金额，最多两位小数。")
            : tr("Check the quantity.", "请核对数量。")}
        </span>
      )}
      <ParameterSummary
        label={tr("Tracking settings", "跟踪设置")}
        rows={[
          [tr("Check every", "检查间隔"), intervalLabel(Number(values.interval), tr)],
          [tr("Duration", "有效期"), durationLabel(values.lasts, tr)],
          [
            reduce ? tr("Execution", "执行方式") : tr("Leverage & margin", "杠杆与保证金"),
            position,
          ],
        ]}
        invalid={!intervalValid || !marginValid}
      >
        <div className="alert-inputs">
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
          {!reduce && (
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
        </div>
        {!intervalValid && (
          <span role="alert">{tr("Enter 60–604800 seconds.", "请输入 60–604800 秒。")}</span>
        )}
        {!marginValid && (
          <span role="alert">
            {reduce
              ? tr(
                  "Reduce-only orders cannot change leverage.",
                  "仅减仓不能修改杠杆，请重新说明条件。",
                )
              : tr(
                  "Choose a margin mode and leverage (1–50×).",
                  "请同时选择保证金模式和杠杆倍数（1–50 倍）。",
                )}
          </span>
        )}
      </ParameterSummary>
      <div className="alert-footer">
        <small>
          {offline
            ? tr("Offline. Reconnect before review.", "当前离线，恢复连接后才能复核。")
            : tr("One trigger. Approval starts monitoring only.", "仅触发一次，批准后才开始跟踪。")}
        </small>
        <button className="primary" type="submit" disabled={disabled || offline || !question}>
          {tr("Review conditions", "提交条件复核")}
        </button>
      </div>
    </form>
  );
}
