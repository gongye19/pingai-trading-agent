import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { money } from "../lib/demo";
import type { Candle, Fill } from "../lib/candles";
import { useText } from "./language";

export function TradeChart({ candles, symbol }: { candles: Candle[]; symbol: string }) {
  const tr = useText();
  const count = Math.min(32, candles.length);
  const max = candles.length - count;
  const entries = candles.flatMap((bar, index) => bar.trades.map((trade) => ({ trade, index })));
  const latest = entries.at(-1)?.index ?? candles.length - 1;
  const center = (n: number) => Math.min(max, Math.max(0, n - Math.floor(count / 2)));
  const [first, pan] = useState(() => center(latest));
  const [pinned, pin] = useState(latest);
  const [hover, point] = useState<number>();
  if (!count)
    return (
      <p className="hint">
        {tr(
          "The saved result differs from this replay. Trade markers are unavailable.",
          "回放与已保存的结果不一致，无法核验买卖点。",
        )}
      </p>
    );
  const selected = hover ?? pinned;
  const current = candles[selected];
  const slice = candles.slice(first, first + count);
  const low = Math.min(...slice.map((c) => c.low)),
    high = Math.max(...slice.map((c) => c.high));
  const step = 608 / count;
  const x = (i: number) => 8 + (i + 0.5) * step;
  const y = (price: number) => 222 - ((price - low) / (high - low || 1)) * 178;
  const buys = entries.filter((e) => e.trade.side === "buy").length;
  const prev = entries.findLast((e) => e.index < pinned),
    next = entries.find((e) => e.index > pinned);
  function jump(n: number) {
    pin(n);
    point(undefined);
    if (n < first || n >= first + count) pan(center(n));
  }
  function details(fill: Fill) {
    const entry = candles.find((c) => c.day === fill.entryDay)?.date ?? "D" + fill.entryDay;
    return [
      fill.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出"),
      money(fill.price),
      "×",
      Number(fill.quantity.toFixed(6)),
      "·",
      money(fill.amount),
      fill.hour
        ? tr("Hour " + fill.hour, "第 " + fill.hour + " 小时")
        : fill.side === "sell"
          ? tr("· Opened " + entry, "· " + entry + " 建仓")
          : "",
    ].join(" ");
  }
  return (
    <section className="trade-chart">
      <div className="line trade-heading">
        <b>
          {symbol} · {tr("Daily candles", "日 K 线")}
        </b>
        <div>
          <span className="pos">
            B · {tr("Buy", "买入")} {buys}
          </span>
          <span className="neg">
            S · {tr("Sell", "卖出")} {entries.length - buys}
          </span>
        </div>
      </div>
      <div className="ohlc">
        <b>{current.date ?? "D" + current.day}</b>
        {(["open", "high", "low", "close"] as const).map((key, i) => (
          <span key={key}>
            {tr(["O", "H", "L", "C"][i], ["开", "高", "低", "收"][i])} {current[key].toFixed(2)}
          </span>
        ))}
      </div>
      <svg
        className="tape"
        viewBox="0 0 690 290"
        tabIndex={0}
        role="group"
        aria-label={tr(
          "Daily prices and trades. Use arrow keys to select a day.",
          "每日价格和成交。用左右方向键切换交易日。",
        )}
        onMouseLeave={() => point(undefined)}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            jump(Math.max(0, Math.min(candles.length - 1, pinned + (e.key === "ArrowLeft" ? -1 : 1))));
          }
        }}
      >
        {[0, 1, 2, 3, 4].map((i) => {
          const value = low + ((high - low) * i) / 4;
          return (
            <g key={i}>
              <line x1={8} x2={619} y1={y(value)} y2={y(value)} stroke="#e6e6e5" strokeDasharray="4 4" />
              <text x={686} y={y(value) + 4} textAnchor="end">
                {value.toFixed(2)}
              </text>
            </g>
          );
        })}
        {slice.map((bar, i) => {
          const index = i + first,
            mid = x(i),
            color = bar.close >= bar.open ? "var(--green)" : "var(--red)";
          return (
            <g
              key={bar.day}
              className="candle"
              data-day={bar.day}
              onMouseEnter={() => point(index)}
              onClick={() => pin(index)}
            >
              <rect
                x={mid - step / 2}
                y={0}
                width={step}
                height={270}
                fill={selected === index ? "#f4f4f3" : "transparent"}
              />
              {selected === index && (
                <line x1={mid} x2={mid} y1={6} y2={262} stroke="#aaa" strokeDasharray="3 3" />
              )}
              <line
                x1={mid}
                x2={mid}
                y1={y(bar.high)}
                y2={y(bar.low)}
                stroke={color}
                strokeWidth={1.5}
              />
              <rect
                x={mid - step * 0.29}
                width={step * 0.58}
                y={Math.min(y(bar.open), y(bar.close))}
                height={Math.max(1.5, Math.abs(y(bar.open) - y(bar.close)))}
                fill={color}
                rx={1}
              />
              {(i === 0 || i === count - 1 || (i % 6 === 0 && i < count - 3)) && (
                <text
                  x={mid}
                  y={284}
                  textAnchor={i === 0 ? "start" : i === count - 1 ? "end" : "middle"}
                >
                  {bar.date?.slice(5) ?? "D" + bar.day}
                </text>
              )}
              {bar.trades.map((fill) => {
                const buy = fill.side === "buy",
                  cy = buy ? y(bar.low) + 22 : y(bar.high) - 22;
                const ink = buy ? "var(--green)" : "var(--red)";
                return (
                  <g key={fill.side} data-side={fill.side} aria-label={details(fill)}>
                    <line x1={mid} y1={y(fill.price)} x2={mid} y2={cy} stroke={ink} strokeWidth={1.2} />
                    <circle
                      cx={mid}
                      cy={y(fill.price)}
                      r={3.5}
                      stroke="white"
                      strokeWidth={1.5}
                      fill={ink}
                    />
                    <circle cx={mid} cy={cy} r={8.6} fill={ink} />
                    <text x={mid} y={cy + 4} textAnchor="middle" className="trade-letter">
                      {buy ? "B" : "S"}
                    </text>
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      {max > 0 && (
        <input
          className="pan-chart"
          type="range"
          min={0}
          max={max}
          value={first}
          aria-label={tr("Move chart window", "移动 K 线窗口")}
          onChange={(e) => {
            const value = Number(e.target.value);
            pan(value);
            point(undefined);
            pin(value + Math.floor(count / 2));
          }}
        />
      )}
      <div className="line trade-selection">
        <div aria-live="polite">
          {current.trades.map((fill) => (
            <div className={fill.side === "buy" ? "pos" : "neg"} key={fill.side}>
              {current.date ?? "D" + current.day} · {details(fill)}
            </div>
          ))}
          {!current.trades.length && <small>{tr("No fills on this day", "当日无成交")}</small>}
        </div>
        <div className="actions">
          <button
            type="button"
            className="icon-btn"
            aria-label={tr("Previous trade day", "上一个成交日")}
            disabled={!prev}
            onClick={() => prev && jump(prev.index)}
          >
            <ChevronLeft />
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label={tr("Next trade day", "下一个成交日")}
            disabled={!next}
            onClick={() => next && jump(next.index)}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      <details className="evidence">
        <summary>
          {tr("Simulated trade log ·")} {entries.length}
        </summary>
        <div className="ledger">
          {entries.map(({ trade, index }) => (
            <button
              type="button"
              key={index + trade.side}
              onClick={() => jump(index)}
              className="line"
              aria-pressed={index === pinned}
            >
              <span>{candles[index].date ?? "D" + candles[index].day}</span>
              <span className={trade.side === "buy" ? "pos" : "neg"}>{details(trade)}</span>
            </button>
          ))}
          {!entries.length && <small>{tr("No fills")}</small>}
        </div>
      </details>
    </section>
  );
}
