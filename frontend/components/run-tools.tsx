import { useEffect, useState } from "react";
import { ArrowRight, FlaskConical } from "lucide-react";
import { id, money, isStock } from "../lib/demo";
import {
  duration,
  paperLimits,
  describe,
  periodName,
  simulate,
  trialTitle,
  bases,
  windows,
  type Trial,
  type Studio,
  type Paper,
} from "../lib/studio";
import { useText } from "./language";
import { Sheet } from "./panels";

export function Progress({ trial: t }: { trial: Trial }) {
  const tr = useText(),
    [clock, tick] = useState(Date.now);
  useEffect(() => {
    if (t.remote) return;
    const timer = setInterval(() => tick(Date.now()), 300);
    return () => clearInterval(timer);
  }, [t.remote]);
  if (t.remote)
    return (
      <span className="run-progress" role="status">
        <small>Yahoo Finance · {tr("Running historical backtest", "正在回放历史行情")}</small>
        <progress />
      </span>
    );
  const pct = Math.min(99, Math.max(0, Math.floor(((clock - (t.started ?? clock)) * 100) / duration)));
  return (
    <span className="run-progress" role="status">
      <small>
        {tr("Local sandbox preview", "本地沙箱预览")} ·{" "}
        {pct < 18 ? tr("Queued", "排队中") : tr("Replaying sample", "回放示例数据")} · {pct}%
      </small>
      <progress value={pct} max={100} />
    </span>
  );
}
export function RunCard({
  trial: t,
  go,
  stop,
  publish,
  paper,
}: {
  trial: Trial;
  go: (path: string) => void;
  stop: () => void;
  publish: () => void;
  paper?: Paper;
}) {
  const tr = useText();
  return (
    <section className="run-card card" aria-live="polite" data-run={t.id}>
      <div className="line">
        <strong>
          <FlaskConical size={16} /> {trialTitle(t)}
        </strong>
        <small>{tr(t.state)}</small>
      </div>
      {t.state === "Running" ? (
        <Progress trial={t} />
      ) : (
        t.result && (
          <p>
            {t.remote
              ? "Yahoo Finance · " + t.remote.plan.mode.toUpperCase()
              : tr("Sample replay", "示例回测")}{" "}
            · {tr(periodName(t.window))} · {tr("Net P&L")}{" "}
            <b className={t.result.net < 0 ? "neg" : "pos"}>{money(t.result.net, true)}</b> ·{" "}
            {tr("Max drawdown")} {t.result.drawdown.toFixed(2)}%
          </p>
        )
      )}
      {t.remote && t.outcome && <p>{tr(t.outcome)}</p>}
      <div className="actions start">
        <button className="subtle" onClick={() => go("experiment/" + t.id)}>
          {tr("View experiment", "查看实验")}
          <ArrowRight size={14} />
        </button>
        {t.state === "Running" && (
          <button className="subtle" onClick={stop}>
            {tr("Cancel run")}
          </button>
        )}
        {paper ? (
          <button className="subtle" onClick={() => go("strategy/" + paper.id)}>
            {tr("View paper strategy", "查看模拟策略")}
          </button>
        ) : (
          !t.remote &&
          !t.archived &&
          !!t.result?.fills.length && (
            <button className="secondary" onClick={publish}>
              {tr("Publish to paper")}
            </button>
          )
        )}
      </div>
    </section>
  );
}
export function ClarifyRun({
  initial,
  start,
  close,
}: {
  initial: Trial;
  start: (t: Trial) => void;
  close: () => void;
}) {
  const tr = useText(),
    [t, set] = useState(initial),
    r = t.rule!;
  return (
    <Sheet center title={tr("Confirm experiment", "确认实验条件")} close={close}>
      <form
        className="sheet-body stack"
        onSubmit={(e) => {
          e.preventDefault();
          start(t);
        }}
      >
        <b>{t.idea}</b>
        <div className="two-fields">
          <label>
            {tr("Reference price", "涨跌幅基准")}
            <select
              value={t.basis}
              onChange={(e) => set({ ...t, basis: e.target.value as Trial["basis"] })}
            >
              {bases.map((b) => (
                <option key={b} value={b}>
                  {tr(b)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {tr("Lookback", "回测区间")}
            <select value={t.window} onChange={(e) => set({ ...t, window: +e.target.value })}>
              {windows.map((n) => (
                <option key={n} value={n}>
                  {tr(periodName(n))}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="hint">
          {tr(
            "Three years gives more opportunities to observe rare moves. Compare the latest 30 days separately. Uses synthetic prices only.",
            "建议先看三年，较少见的波动更有机会出现。另看最近 30 天作对照。预览只用合成行情。",
          )}
        </p>
        <div className="two-fields">
          <label>
            {tr("Starting capital ($)", "初始本金（美元）")}
            <input
              required
              type="number"
              min="1"
              max="10000000"
              step=".01"
              value={t.capital || ""}
              onChange={(e) => set({ ...t, capital: +e.target.value })}
            />
          </label>
          <label>
            {tr("Per buy ($)", "每次买入（美元）")}
            <input
              required
              type="number"
              step=".01"
              min="1"
              max={t.capital}
              value={r.amount || ""}
              onChange={(e) => set({ ...t, rule: { ...r, amount: +e.target.value } })}
            />
          </label>
        </div>
        <label>
          {tr("Hold for (sessions)", "持有交易日")}
          <select value={t.hold} onChange={(e) => set({ ...t, hold: +e.target.value })}>
            {[5, 20, 60].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <p>
          {tr(describe(t))} · {tr("Buy at the next open", "次日开盘买入")}
        </p>
        <button className="primary">{tr("Run in background", "后台运行实验")}</button>
      </form>
    </Sheet>
  );
}
export function PublishPaper({
  trial: t,
  data,
  text = "",
  publish,
  close,
}: {
  trial: Trial;
  data: Studio;
  text?: string;
  publish: (s: Paper) => void;
  close: () => void;
}) {
  const tr = useText(),
    r = t.rule!,
    limits = paperLimits(text);
  const [name, rename] = useState(() => {
    let n = r.name;
    for (let i = 2; data.strategies.some((s) => s.name === n); i++) n = r.name + " " + i;
    return n;
  });
  const [capital, cap] = useState(limits.capital ?? t.capital),
    [amount, size] = useState(limits.amount ?? r.amount);
  const valid =
    !!name.trim() &&
    amount >= 1 &&
    amount <= capital &&
    capital <= 10000000 &&
    !t.remote &&
    t.state === "Completed" &&
    !t.archived &&
    !data.strategies.some((s) => s.trialId === t.id) &&
    !!(t.result ?? simulate(t)).fills.length;
  return (
    <Sheet
      center
      title={
        isStock(r.symbol)
          ? tr("Start local replay", "开始本地回放")
          : tr("Paper trading · Hyperliquid Testnet", "模拟盘 · Hyperliquid Testnet")
      }
      close={close}
    >
      <form
        className="sheet-body stack"
        data-step="5"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid)
            publish({
              ...r,
              amount,
              capital,
              name: name.trim(),
              id: id(),
              version: 1,
              trialId: t.id,
              pnl: null,
              active: true,
              realized: 0,
              costs: 0,
              seed: 4,
            });
        }}
      >
        <b>{tr(describe(t))}</b>
        <label>
          {tr("Strategy name")}
          <input required maxLength={55} value={name} onChange={(e) => rename(e.target.value)} />
        </label>
        <div className="two-fields">
          <label>
            {tr("Starting capital ($)", "初始本金（美元）")}
            <input
              name="capital"
              type="number"
              step=".01"
              min="1"
              max="10000000"
              required
              value={capital || ""}
              onChange={(e) => cap(+e.target.value)}
            />
          </label>
          <label>
            {tr("Per buy ($)", "每次买入（美元）")}
            <input
              name="amount"
              type="number"
              step=".01"
              min="1"
              max={capital}
              required
              value={amount || ""}
              onChange={(e) => size(+e.target.value)}
            />
          </label>
        </div>
        {amount > capital && (
          <small role="alert">{tr("Order exceeds capital.", "每笔金额不能超过本金。")}</small>
        )}
        <p className="hint">
          {isStock(r.symbol)
            ? tr(
                "US stocks run locally only. No order will reach Hyperliquid.",
                "美股仅支持本地回放，不向 Hyperliquid 发送订单。",
              )
            : tr(
                "Testnet is disconnected. This saves the strategy locally with no open positions or exchange orders.",
                "Testnet 未连接。策略仅保存在本地，初始为空仓，不会向交易所发单。",
              )}
        </p>
        <div className="actions">
          <button type="button" className="secondary" onClick={close}>
            {tr("Cancel")}
          </button>
          <button className="primary" disabled={!valid}>
            {tr("Confirm publication")}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
