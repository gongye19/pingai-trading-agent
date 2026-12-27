import { useState } from "react";
import type { Bar } from "../../lib/strategies/running";
import { tradingAxis } from "../../lib/experiments/trade-series";
import { useText } from "../shared/language";

export function figure(value: number | null | undefined, signed = false) {
  if (value == null || !Number.isFinite(value)) return "—";
  const precision = Math.abs(value) >= 1 ? 4 : 8;
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: precision,
    signDisplay: signed ? "exceptZero" : "auto",
  });
}
const width = 900;
export function RunningChart({ bars }: { bars: Bar[] }) {
  const tr = useText();
  const [index, select] = useState<number>();
  const last = bars.length - 1;
  const i = Math.min(last, index ?? last);
  const selected = bars[i];
  const low = Math.min(...bars.map((b) => b.low)),
    high = Math.max(...bars.map((b) => b.high));
  const values = bars.flatMap((b) => (b.net === null ? [] : [b.net]));
  const min = Math.min(0, ...values),
    max = Math.max(0, ...values);
  const axis = tradingAxis(width - 36, bars.length, [low, high, min, max]);
  const day = (t: number) => new Date(t).toISOString().slice(0, 16).replace("T", " ");
  const label = day(selected.t) + " UTC";
  const ohlc = [
    "O " + figure(selected.open),
    "H " + figure(selected.high),
    "L " + figure(selected.low),
    "C " + figure(selected.close),
  ];
  const valueText = [
    label,
    ...ohlc,
    tr("Gross P&L", "毛盈亏") + " " + figure(selected.net, true),
  ].join(" · ");
  function chart(price: boolean) {
    const height = price ? 178 : 102;
    const top = price ? high : max,
      bottom = price ? low : min;
    const y = (v: number) =>
      top === bottom ? height / 2 : 15 + ((height - 30) * (top - v)) / (top - bottom);
    const ticks = top === bottom ? [top] : [top, (top + bottom) / 2, bottom];
    const w = Math.min(12, axis.step * 0.62);
    const path = bars
      .map((b, n) =>
        b.net === null
          ? ""
          : (b.gap || bars[n - 1]?.net == null ? "M" : "L") + axis.x(n) + " " + y(b.net),
      )
      .join(" ");
    return (
      <svg
        role="slider"
        tabIndex={0}
        aria-label={price ? tr("Testnet candles", "Testnet 蜡烛图") : tr("Gross P&L", "毛盈亏")}
        aria-valuemin={1}
        aria-valuemax={bars.length}
        aria-valuenow={i + 1}
        aria-valuetext={valueText}
        viewBox={"0 0 " + width + " " + (height + 24)}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          select(axis.indexAt(((e.clientX - box.left) * width) / box.width));
        }}
        onKeyDown={(e) => {
          const dest: Record<string, number> = {
            ArrowLeft: i - 1,
            ArrowRight: i + 1,
            Home: 0,
            End: last,
          };
          if (Object.hasOwn(dest, e.key)) {
            e.preventDefault();
            select(Math.max(0, Math.min(last, dest[e.key])));
          }
        }}
      >
        {ticks.map((v, k) => (
          <g key={k}>
            <line
              x1={axis.left}
              x2={axis.right}
              y1={y(v)}
              y2={y(v)}
              stroke="var(--hair)"
              strokeDasharray="3 4"
            />
            <text x={width - 6} textAnchor="end" y={y(v) + 4}>
              {figure(v)}
            </text>
          </g>
        ))}
        {axis.ticks
          .filter((_, n) => n % 2 === 0 || axis.ticks.length <= 5)
          .map((n) => (
            <text
              key={n}
              x={axis.x(n)}
              textAnchor={n === 0 ? "start" : n === last ? "end" : "middle"}
              y={height + 16}
            >
              {day(bars[n].t).slice(5)}
            </text>
          ))}
        {price ? (
          bars.map((b, n) => {
            const x = axis.x(n),
              color = b.close >= b.open ? "var(--green)" : "var(--red)";
            return (
              <g key={b.t} data-bar={b.t}>
                <line x1={x} x2={x} y1={y(b.high)} y2={y(b.low)} stroke={color} />
                <rect
                  x={x - w / 2}
                  width={w}
                  y={y(Math.max(b.close, b.open))}
                  height={Math.max(1, Math.abs(y(b.close) - y(b.open)))}
                  fill={color}
                />
                {b.trades.some((f) => f.side === "buy") && (
                  <path d={`M${x},${y(b.low) + 2}l-4,7h8Z`} fill="var(--green)" />
                )}
                {b.trades.some((f) => f.side === "sell") && (
                  <path d={`M${x},${y(b.high) - 2}l-4,-7h8Z`} fill="var(--red)" />
                )}
              </g>
            );
          })
        ) : (
          <>
            <path d={path} fill="none" stroke="var(--blue)" strokeWidth={1.8} />
            {bars.map(
              (b, n) =>
                b.net !== null &&
                (n === last || b.gap || bars[n + 1]?.gap || n === i || b.trades.length > 0) && (
                  <circle
                    key={b.t}
                    cx={axis.x(n)}
                    cy={y(b.net)}
                    r={n === i ? 4 : 2.5}
                    fill="var(--blue)"
                  />
                ),
            )}
          </>
        )}
        <line
          x1={axis.x(i)}
          x2={axis.x(i)}
          y1="0"
          y2={height}
          stroke="var(--blue)"
          strokeDasharray="4 3"
        />
      </svg>
    );
  }
  return (
    <div className="running-chart">
      <div className="running-line">
        <strong>{label}</strong>
        {ohlc.map((f) => (
          <span key={f}>{f}</span>
        ))}
        <span className="run-buy">▲ {tr("Buy", "买")}</span>
        <span className="run-sell">▼ {tr("Sell", "卖")}</span>
      </div>
      {chart(true)}
      {!!values.length && (
        <>
          <div className="running-line">
            <strong>
              {tr("Gross P&L at close", "收盘毛盈亏")} · {figure(selected.net, true)}
            </strong>
            <span>
              {tr(
                "From Testnet fills, excluding fees and funding",
                "按测试网成交计算，未扣手续费及资金费",
              )}
            </span>
          </div>
          {chart(false)}
        </>
      )}
      {selected.trades.length > 0 && (
        <div className="running-line">
          {selected.trades.map((f, n) => (
            <span key={n} className={f.side === "buy" ? "run-buy" : "run-sell"}>
              {f.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} {f.size} × {f.price}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
