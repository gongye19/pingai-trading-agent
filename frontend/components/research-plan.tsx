import { FlaskConical } from "lucide-react";
import { money } from "../lib/demo";
import type { Proposal } from "../lib/research";
import { useText } from "./language";

export function ResearchPlan({ proposal, confirm }: { proposal: Proposal; confirm?: () => void }) {
  const tr = useText(),
    p = proposal.plan;
  return (
    <section className="run-card card research-plan">
      <div className="line">
        <strong>
          <FlaskConical size={16} />
          {p.symbol} · {p.name}
        </strong>
        <small>{p.mode === "python" ? "Python · Monty" : "DSL"}</small>
      </div>
      <p>
        {p.mode === "python"
          ? p.condition
          : p.symbol +
            " " +
            (p.direction === "drops" ? tr("drops", "下跌") : tr("rises", "上涨")) +
            " ≥ " +
            p.pct +
            "% · " +
            tr(p.basis)}{" "}
        ·{" "}
        {p.crossing ? tr("First crossing", "首次穿越") : tr("Every qualifying close", "每次收盘满足时")}
      </p>
      <p>
        {p.days} {tr("calendar days", "个自然日")} · {tr("Capital", "本金")} {money(p.capital)} ·{" "}
        {tr("Buy", "每次买入")} {money(p.amount)} · {tr("Hold", "持有")} {p.hold}{" "}
        {tr("sessions", "个交易日")}
      </p>
      {p.code && (
        <details>
          <summary>
            {tr("Signal code and tests", "信号代码与测试")} · {p.checks.length}
          </summary>
          <pre>{p.code}</pre>
          {p.checks.map((c, i) => (
            <small key={i}>
              {JSON.stringify(c.closes)} → {String(c.expected)}
              <br />
            </small>
          ))}
        </details>
      )}
      <small>
        {p.source === "hyperliquid" ? "Hyperliquid Testnet" : "Yahoo Finance"} ·{" "}
        {tr("Daily bars, next-open fills, no costs. No orders sent.", "日线 · 次日开盘成交，不计费用。不会下单。")}
        {p.missing === "skip" && (
          <>
            {" "}
            · {tr("Empty or invalid rows are skipped.", "跳过空值或异常行。")}
          </>
        )}
      </small>
      {confirm && (
        <div className="actions start">
          <button className="primary" onClick={confirm}>
            {tr("Confirm & run", "确认并回测")}
          </button>
        </div>
      )}
    </section>
  );
}
