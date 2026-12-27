import { plotDate } from "./plot-date";
import { TradeChart } from "../experiments/trade-chart";
import { useText } from "./language";
import { money as priced } from "../../lib/api/market";
import { useId, useState } from "react";
import { ArrowDownRight, ArrowUpRight, Eye, EyeOff } from "lucide-react";
import {
  isStock,
  days,
  money,
  ranges,
  replay,
  series,
  type Period,
  type Rule,
  type Strategy,
} from "../../lib/local/demo";

export function Sparkline({
  value,
  seed,
  period = "30D",
}: {
  value: number;
  seed: number;
  period?: Period;
}) {
  const pts = series(value, period, seed, 46);
  const min = Math.min(...pts),
    max = Math.max(...pts);
  return (
    <svg viewBox="0 0 100 32" className="sparkline" aria-hidden="true">
      <polyline
        fill="none"
        stroke={value >= 0 ? "var(--green)" : "var(--red)"}
        strokeWidth="1.65"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={pts
          .map(
            (v, i) =>
              ((i * 98) / 45 + 1).toFixed(2) +
              "," +
              (28 - ((v - min) / (max - min || 1)) * 24).toFixed(2),
          )
          .join(" ")}
      />
    </svg>
  );
}

function stamp(fraction: number, period: Period, asOf: number, language: string) {
  const d = new Date(asOf - (1 - fraction) * days[period] * 86400000);
  return d.toLocaleString(
    language,
    period === "1D"
      ? { hour: "numeric", minute: "2-digit", timeZone: "Asia/Hong_Kong" }
      : { month: "short", day: "numeric", timeZone: "Asia/Hong_Kong" },
  );
}

export function Plot({
  points,
  period,
  asOf,
  compact = false,
  sampleDays,
  dates,
  chartLabel,
  currency = "USD",
}: {
  points: number[];
  period: Period;
  asOf: number;
  compact?: boolean;
  sampleDays?: number;
  dates?: string[];
  chartLabel?: string;
  // Dollars by default; Testnet prices read in their token, e.g. 1.25 USDC.
  currency?: string;
}) {
  const tr = useText();
  const uid = useId().replaceAll(":", "");
  const [cursor, setCursor] = useState<number | null>(null);
  const lo = Math.min(...points),
    hi = Math.max(...points);
  // Dollar charts keep cent ticks; token prices such as 0.0123 USDC need finer ones.
  const step = Math.max(currency === "USD" ? 0.01 : Math.abs(hi) * 1e-4 || 1e-8, (hi - lo) / 4);
  const power = 10 ** Math.floor(Math.log10(step));
  const tick =
    ([1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8, 10].find((x) => x * power >= step) ?? 10) * power;
  const bottom = Math.floor(lo / tick) * tick;
  const rows = Math.max(1, Math.ceil((hi - bottom) / tick));
  const top = bottom + tick * rows;
  const x = (i: number) => (100 * i) / (points.length - 1),
    y = (v: number) => (100 * (top - v)) / (top - bottom);
  const path = points.map((v, i) => (i ? "L" : "M") + x(i).toFixed(3) + " " + y(v).toFixed(3)).join(" ");
  const selected = cursor == null ? null : Math.min(cursor, points.length - 1);
  const change = points.at(-1)! - points[0];
  const color = change < 0 ? "var(--red)" : change > 0 ? "var(--green)" : "var(--blue)";
  const stampAt = (fraction: number) =>
    dates?.length
      ? plotDate(dates, points.length, fraction)
      : sampleDays
        ? "D" + Math.round(fraction * sampleDays)
        : stamp(fraction, period, asOf, tr("en-US", "zh-CN"));
  const label = (i: number) => stampAt(i / (points.length - 1));
  const unit = currency === "USD" ? "$" : "";
  const price = (v: number) => (currency === "USD" ? money(v) : priced(v, currency));
  // Enough decimals to tell ticks apart, also for prices below one.
  const places = tick < 1 ? Math.max(2, Math.ceil(-Math.log10(tick)) + 1) : tick % 1 ? 1 : 0;
  const fmt = (v: number) =>
    Math.abs(v) >= 10000
      ? (v < 0 ? "−" : "") + unit + Number((Math.abs(v) / 1000).toFixed(1)) + "k"
      : (v < 0 ? "−" : "") +
        unit +
        Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: places });
  return (
    <div className={"plot " + (compact ? "compact" : "")}>
      <div
        className="graph"
        tabIndex={0}
        role="slider"
        aria-label={chartLabel ?? tr("Simulated P&L history")}
        aria-valuemin={0}
        aria-valuemax={points.length - 1}
        aria-valuenow={selected ?? points.length - 1}
        aria-valuetext={
          label(selected ?? points.length - 1) + " " + price(points[selected ?? points.length - 1])
        }
        onKeyDown={(e) => {
          if (e.key === "Escape") setCursor(null);
          if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
            e.preventDefault();
            setCursor(
              Math.min(
                points.length - 1,
                Math.max(0, (selected ?? points.length - 1) + (e.key === "ArrowLeft" ? -1 : 1)),
              ),
            );
          }
        }}
        onPointerMove={(e) => {
          const b = e.currentTarget.getBoundingClientRect();
          setCursor(
            Math.round(Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)) * (points.length - 1)),
          );
        }}
        onPointerLeave={() => setCursor(null)}
        onBlur={() => setCursor(null)}
      >
        {Array.from({ length: rows + 1 }, (_, i) => (
          <div key={i} className="gridline" style={{ top: (100 * i) / rows + "%" }}>
            <span>{fmt(top - i * tick)}</span>
          </div>
        ))}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id={uid} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor={color} stopOpacity=".21" />
              <stop offset="1" stopColor={color} stopOpacity=".006" />
            </linearGradient>
          </defs>
          <path d={path + " L100 100H0Z"} fill={"url(#" + uid + ")"} />
          <path
            d={path}
            fill="none"
            stroke={color}
            strokeWidth={compact ? 1.8 : 2.25}
            strokeLinecap="round"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <i
          className="end-point"
          style={{
            background: color,
            top: y(points[selected ?? points.length - 1]) + "%",
            left: x(selected ?? points.length - 1) + "%",
          }}
        />
        {selected !== null && (
          <div className="cross" style={{ left: x(selected) + "%" }}>
            <div className={x(selected) > 55 ? "to-left" : ""}>
              {label(selected)}
              <strong>{price(points[selected])}</strong>
            </div>
          </div>
        )}
        <div className="dates">
          {Array.from({ length: 6 }, (_, i) => (
            <span key={i}>{stampAt(i / 5)}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PeriodPicker({ range, choose }: { range: Period; choose: (period: Period) => void }) {
  const tr = useText();
  return (
    <div className="seg" role="group" aria-label={tr("Chart period")}>
      {ranges.map((r) => (
        <button key={r} data-range={r} aria-pressed={range === r} onClick={() => choose(r)}>
          {tr(r)}
        </button>
      ))}
    </div>
  );
}

export function Performance({
  strategies,
  asOf,
  seed = 0,
}: {
  strategies: Strategy[];
  asOf: number;
  seed?: number;
}) {
  const tr = useText();
  const [range, choose] = useState<Period>("30D");
  const [hidden, hide] = useState(false);
  const sum = (key: "pnl" | "realized" | "costs") => strategies.reduce((a, s) => a + (s[key] ?? 0), 0);
  const net = sum("pnl"),
    costs = sum("costs"),
    realized = sum("realized");
  const points = series(net, range, seed);
  const diff = net - points[0];
  const Icon = diff >= 0 ? ArrowUpRight : ArrowDownRight;
  const value = (v: number) => (hidden ? "••••••" : money(v));
  if (strategies.every((s) => s.pnl === null))
    return (
      <section className="card empty">
        <strong>{tr("No fills yet")}</strong>
        <p>
          {tr("Simulated P&L will appear here after the first fill. Backtest results are separate.")}
        </p>
      </section>
    );
  return (
    <section className="card performance">
      <div className="chart-top">
        <div>
          <div className="pnl-label">
            {tr("Total P&L")}{" "}
            <button
              className="icon-btn"
              aria-label={hidden ? tr("Show amounts") : tr("Hide amounts")}
              onClick={() => hide(!hidden)}
            >
              {hidden ? <EyeOff /> : <Eye />}
            </button>
          </div>
          <div className="figure">{value(net)}</div>
          <div className="change">
            <span className={diff < 0 ? "neg" : "pos"}>
              <Icon size={16} />
              {hidden ? "••••" : money(Math.abs(diff))}
            </span>{" "}
            {range === "All"
              ? tr("all time")
              : range === "1D"
                ? tr("past 24 hours")
                : tr("past " + days[range] + " days", "过去 " + days[range] + " 天")}
          </div>
        </div>
        <PeriodPicker range={range} choose={choose} />
      </div>
      {hidden ? (
        <div className="plot empty">{tr("Amounts hidden")}</div>
      ) : (
        <Plot key={range} points={points} period={range} asOf={asOf} />
      )}
      <div className="totals">
        <div>
          {tr("Realized P&L")}
          <strong>{value(realized)}</strong>
        </div>
        <div>
          {tr("Unrealized P&L")}
          <strong>{value(net - realized + costs)}</strong>
        </div>
        <div>
          {strategies.every((s) => isStock(s.symbol)) ? tr("Fees") : tr("Fees & funding")}
          <strong>{value(-costs)}</strong>
        </div>
      </div>
    </section>
  );
}

export function Replay({ rule, asOf }: { rule: Rule; asOf: number }) {
  const tr = useText();
  const { net, cost, fills, points, candles } = replay(rule);
  return (
    <div className="replay">
      <div className="line">
        <strong>{tr("30-day backtest")}</strong>
        <span className="tag">{tr("Synthetic")}</span>
      </div>
      <div className="results">
        <b className={net < 0 ? "neg" : "pos"}>{money(net, true)}</b>
        <span>
          {fills} {tr("buys ·")} {money(cost)} {tr("invested")}
        </span>
      </div>
      <TradeChart key={rule.symbol} symbol={rule.symbol} candles={candles} />
      <details className="evidence">
        <summary>{tr("Backtest P&L")}</summary>
        <Plot points={points} period="30D" asOf={asOf} compact />
      </details>
      <small>
        {isStock(rule.symbol)
          ? tr("30 synthetic sessions without a market calendar.")
          : tr("Illustration only.")}{" "}
        {tr("First qualifying hourly close each day, held to the end. No fees or slippage.")}{" "}
        {rule.today ? tr("The replay repeats today’s rule across 30 days.") : ""}
      </small>
    </div>
  );
}
