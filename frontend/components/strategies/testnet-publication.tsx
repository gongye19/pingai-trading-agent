import { useEffect, useRef, useState } from "react";
import type { Trial } from "../../lib/local/studio";
import { ApiError } from "../../lib/api/research";
import {
  hasPerpetual,
  publishTestnet,
  sameSigner,
  sameVersion,
  strategyFor,
  validBudget,
} from "../../lib/strategies/testnet-publication";
import { AccessLink } from "../accounts/wallet-access";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import { ParameterSummary } from "../shared/parameter-summary";
import { Sheet } from "../workspace/panels";

export function TestnetPublication({ trial, close }: { trial: Trial; close: () => void }) {
  const tr = useText(),
    ops = useOps();
  const plan = trial.remote!.plan;
  const [review] = useState(() => ({
    address: ops.address,
    signing: ops.signing,
    agentId: ops.agentId,
    previous: strategyFor(ops.items, trial.id),
  }));
  const [capital, setCapital] = useState(String(plan.capital));
  const [amount, setAmount] = useState(String(plan.amount));
  const [market, setMarket] = useState<"loading" | "found" | "missing" | "failed">("loading");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const locked = useRef(false),
    mounted = useRef(false);
  const budget = { capital: Number(capital), usd: Number(amount) };
  const valid = validBudget(budget);
  const changed =
    !sameSigner(review, ops) || !sameVersion(review.previous, strategyFor(ops.items, trial.id));
  const offline = ops.offline || ops.loading || !ops.enabled;
  const unavailable = offline || changed || !valid || market !== "found" || busy || !!error;
  const unsupported =
    tr("No matching Testnet perpetual for ", "Testnet 无匹配的永续合约 · ") + plan.symbol;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    let current = true;
    setMarket("loading");
    void hasPerpetual(plan.symbol).then(
      (found) => {
        if (current) setMarket(found ? "found" : "missing");
      },
      () => {
        if (current) setMarket("failed");
      },
    );
    return () => {
      current = false;
    };
  }, [plan.symbol, retry]);

  async function confirm() {
    if (locked.current || unavailable) return;
    locked.current = true;
    setBusy(true);
    try {
      await publishTestnet(trial, review, budget, () => mounted.current);
      close();
    } catch (e) {
      const code = e instanceof ApiError ? e.status : 0;
      setError(
        e instanceof ApiError && e.detail === "unsupported-perpetual"
          ? unsupported
          : code === 403 || code === 409
            ? tr(
                "Account, signing authority or strategy changed. Close and review again.",
                "账户、授权或策略已变化，请关闭后重新核对。",
              )
            : code === 422
              ? tr(
                  "Testnet refused this market or amount. Check the contract and limits.",
                  "Testnet 不支持该市场或金额，请核对合约和限额。",
                )
              : tr(
                  "Could not verify the result. Check the latest strategies before retrying.",
                  "无法核实结果，请先核对最新策略状态，避免重复操作。",
                ),
      );
    } finally {
      await ops.refresh();
      locked.current = false;
      setBusy(false);
    }
  }

  return (
    <Sheet
      title={tr("Move to Testnet", "移至 Testnet")}
      center
      close={() => {
        if (!locked.current) close();
      }}
    >
      <div className="sheet-body testnet-publication" aria-busy={busy}>
        <div>
          <strong>
            {plan.symbol} · {plan.side === "short" ? tr("Short", "做空") : tr("Long", "做多")} ·{" "}
            {tr("Hold", "持有")} {plan.hold} {tr("sessions", "交易日")}
          </strong>
          <p>{plan.condition}</p>
          <small>
            {plan.crossing
              ? tr("First day of each signal", "每次连续满足条件的首日触发")
              : tr("Each qualifying session", "每个满足条件的交易日")}
          </small>
        </div>
        <ParameterSummary
          label={tr("Testnet budget", "测试网预算")}
          rows={[
            [tr("Capital", "本金"), "$" + capital],
            [tr("Per order", "每笔委托"), "$" + amount],
          ]}
          invalid={!valid}
          disabled={busy || !!error}
        >
          <div className="op-fields">
            <label>
              {tr("Capital · USD", "本金 · 美元")}
              <input
                name="capital"
                value={capital}
                onChange={(e) => setCapital(e.target.value)}
                disabled={busy || !!error}
                required
                type="number"
                inputMode="decimal"
                min={10}
                max={10000000}
                step="0.01"
              />
            </label>
            <label>
              {tr("Per order · USD", "每笔 · 美元")}
              <input
                name="amount"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                disabled={busy || !!error}
                required
                type="number"
                inputMode="decimal"
                min={10}
                max={1000}
                step="0.01"
              />
            </label>
          </div>
        </ParameterSummary>
        {!valid && (
          <small role="alert">
            {tr(
              "Use up to two decimals. Enter $10–1,000 per order, up to capital ($10–10,000,000).",
              "金额最多两位小数。本金 10–10,000,000 美元，单笔 10–1,000 美元且不超过本金。",
            )}
          </small>
        )}
        {review.address && (
          <div className="publication-account">
            <small>{tr("Hyperliquid Testnet account", "Hyperliquid Testnet 账户")}</small>
            <code>{review.address}</code>
          </div>
        )}
        {offline ? (
          <p role="alert">{tr("Workspace unavailable", "工作区暂不可用")}</p>
        ) : !ops.signing || !ops.address ? (
          <AccessLink need={ops.address ? "signing" : "address"} />
        ) : (
          changed &&
          !busy &&
          !error && (
            <p role="alert">
              {tr("Settings changed. Close and review again.", "设置已变化，请关闭后重新核对。")}
            </p>
          )
        )}
        {market === "loading" && (
          <small role="status">{tr("Checking the perpetual…", "正在核对永续合约…")}</small>
        )}
        {market === "missing" && <p role="alert">{unsupported}</p>}
        {market === "failed" && (
          <div className="line" role="alert">
            {tr("Contract lookup failed", "无法核实合约")}
            <button className="subtle" onClick={() => setRetry((n) => n + 1)}>
              {tr("Retry", "重试")}
            </button>
          </div>
        )}
        <p className="publication-warning">
          {tr(
            "Signals can place Testnet orders even after you close this page. Pause or stop the strategy to end automatic orders.",
            "启用后，满足条件会自动在 Testnet 下单。关闭页面后仍会运行，直至你暂停或停止策略。",
          )}
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="actions">
          <button className="secondary" disabled={busy} onClick={close}>
            {error ? tr("Close", "关闭") : tr("Cancel", "取消")}
          </button>
          <button className="primary" disabled={unavailable} onClick={() => void confirm()}>
            {busy ? tr("Checking…", "核验中…") : tr("Confirm & start", "确认并启动")}
          </button>
        </div>
      </div>
    </Sheet>
  );
}
