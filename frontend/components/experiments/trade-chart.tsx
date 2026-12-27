import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from "lucide-react";
import { memo, useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { money } from "../../lib/local/demo";
import type { Candle, Fill } from "../../lib/local/candles";
import { tradingAxis } from "../../lib/experiments/trade-series";
import { useText } from "../shared/language";

function scale(low: number, high: number, height: number, inset: number) {
  const y = (value: number) =>
    high === low ? height / 2 : inset + ((height - 2 * inset) * (high - value)) / (high - low);
  const ticks = high === low ? [low] : [0, 1, 2, 3, 4].map((i) => low + ((high - low) * i) / 4);
  return { y, ticks, height };
}
function date(bar: Candle) {
  return bar.date || "D" + bar.day;
}
type Axis = ReturnType<typeof tradingAxis>;
type Scale = ReturnType<typeof scale>;

function Marker({
  bar,
  fill,
  mid,
  y,
  compact,
  selected,
}: {
  bar: Candle;
  fill: Fill;
  mid: number;
  y: Scale["y"];
  compact: boolean;
  selected?: boolean;
}) {
  const { side } = fill;
  const buy = side === "buy",
    color = buy ? "var(--green)" : "var(--red)";
  const edge = y(buy ? bar.low : bar.high);
  const cy = edge + (buy ? 1 : -1) * (compact ? 5 : 14);
  return (
    <g data-side={selected ? undefined : side} data-selected-side={selected ? side : undefined}>
      {!compact && <line x1={mid} y1={edge} x2={mid} y2={cy} stroke={color} />}
      {selected && (
        <circle cx={mid} cy={y(fill.price)} r={3.2} fill={color} stroke="white" strokeWidth={1.2} />
      )}
      <circle
        cx={mid}
        cy={cy}
        r={compact ? 2.4 : 8}
        fill={color}
        stroke={selected ? "white" : undefined}
        strokeWidth={1.5}
      />
      {!compact && (
        <text className="trade-letter" x={mid} y={cy + 3.5} textAnchor="middle">
          {buy ? "B" : "S"}
        </text>
      )}
    </g>
  );
}

// Keep the long historical series stable while the shared cursor moves.
const PriceBars = memo(function PriceBars({
  bars,
  axis,
  scale,
}: {
  bars: Candle[];
  axis: Axis;
  scale: Scale;
}) {
  const { y } = scale;
  const body = Math.max(0.65, Math.min(13, axis.step * 0.6));
  const spacing = Math.ceil(18 / axis.step);
  const crowded = (i: number) =>
    bars
      .slice(Math.max(0, i - spacing + 1), i + spacing)
      .some((bar) => bar !== bars[i] && bar.trades.length);
  return (
    <g>
      {bars.map((bar, i) => {
        const mid = axis.x(i),
          color = bar.close >= bar.open ? "var(--green)" : "var(--red)";
        return (
          <g className="candle" key={bar.day} data-day={bar.day}>
            <line
              x1={mid}
              x2={mid}
              y1={y(bar.high)}
              y2={y(bar.low)}
              stroke={color}
              strokeWidth={Math.min(body, 1.2)}
            />
            <rect
              x={mid - body / 2}
              width={body}
              y={Math.min(y(bar.open), y(bar.close))}
              height={Math.max(1, Math.abs(y(bar.open) - y(bar.close)))}
              fill={color}
              rx={0.6}
            />
            {bar.trades.map((fill, n) => (
              <Marker key={n} bar={bar} fill={fill} mid={mid} y={y} compact={crowded(i)} />
            ))}
          </g>
        );
      })}
    </g>
  );
});

function Grid({
  axis,
  scale,
  bars,
  width,
}: {
  axis: Axis;
  scale: Scale;
  bars: Candle[];
  width: number;
}) {
  const { ticks, height, y } = scale;
  const multiYear = bars[0].date?.slice(0, 4) !== bars.at(-1)?.date?.slice(0, 4);
  return (
    <>
      {ticks.map((value, i) => (
        <g key={i}>
          <line
            x1={axis.left}
            x2={axis.right}
            y1={y(value)}
            y2={y(value)}
            stroke="var(--hair)"
            strokeDasharray={value === 0 ? undefined : "4 4"}
          />
          <text x={width - 1} y={y(value) + 4} textAnchor="end">
            {value.toFixed(2)}
          </text>
        </g>
      ))}
      {axis.ticks.map((i) => (
        <text
          key={i}
          x={axis.x(i)}
          y={height + 14}
          textAnchor={
            bars.length === 1
              ? "middle"
              : i === 0
                ? "start"
                : i === bars.length - 1
                  ? "end"
                  : "middle"
          }
        >
          {bars[i].date?.slice(multiYear ? 2 : 5) ?? date(bars[i])}
        </text>
      ))}
    </>
  );
}

function chartData(
  candles: Candle[],
  pnl: number[] | undefined,
  width: number,
  first: number,
  count: number,
) {
  const bars = candles.slice(first, first + count),
    values = pnl?.slice(first, first + count);
  const low = Math.min(...bars.map((c) => c.low)),
    high = Math.max(...bars.map((c) => c.high));
  const min = Math.min(0, ...(values ?? [])),
    max = Math.max(0, ...(values ?? []));
  const axis = tradingAxis(width, count, [low, high, min, max]);
  const price = scale(low, high, width < 500 ? 158 : 198, 26);
  const profit = scale(min, max, width < 500 ? 118 : 155, 10);
  const path = values
    ?.map((v, i) => (i ? "L" : "M") + axis.x(i).toFixed(2) + " " + profit.y(v).toFixed(2))
    .join(" ");
  return { bars, axis, price, profit, path };
}

export function TradeChart({
  candles,
  symbol,
  pnl,
}: {
  candles: Candle[];
  symbol: string;
  pnl?: number[];
}) {
  const tr = useText();
  const gradient = useId();
  const root = useRef<HTMLElement>(null);
  const [width, resize] = useState(640);
  const last = candles.length - 1;
  const [selected, select] = useState(() => {
    const latest = candles.findLastIndex((c) => c.trades.length);
    return latest < 0 ? last : latest;
  });
  const [start, pan] = useState<number>();
  const count = start === undefined ? candles.length : Math.min(32, candles.length);
  const first = Math.min(start ?? 0, candles.length - count);
  const { bars, axis, price, profit, path } = useMemo(
    () => chartData(candles, pnl, width, first, count),
    [candles, pnl, width, first, count],
  );
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const observe = new ResizeObserver(([entry]) =>
      resize(Math.max(1, Math.floor(entry.contentRect.width))),
    );
    observe.observe(el);
    return () => observe.disconnect();
  }, []);
  if (!count) return <p className="hint">{tr("No candles saved", "未保存蜡烛图数据")}</p>;
  const current = candles[selected];
  const prev = candles.findLastIndex((bar, i) => i < selected && bar.trades.length);
  const next = candles.findIndex((bar, i) => i > selected && bar.trades.length);
  function jump(index: number) {
    const target = Math.max(0, Math.min(last, index));
    select(target);
    if (target < first) pan(target);
    if (target >= first + count) pan(target - count + 1);
  }
  function point(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    jump(first + axis.indexAt(((e.clientX - box.left) * width) / box.width));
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
        : fill.entryDay !== current.day
          ? tr("· Opened " + entry, "· " + entry + " 建仓")
          : "",
    ].join(" ");
  }
  const mid = axis.x(selected - first);
  const color = (pnl?.at(-1) ?? 0) < 0 ? "var(--red)" : "var(--blue)";
  const valueText = [
    date(current),
    pnl && money(pnl[selected], true),
    tr("Close", "收盘") + " " + current.close.toFixed(2),
    ...current.trades.map(details),
  ]
    .filter(Boolean)
    .join(" · ");
  function plot(isPrice: boolean) {
    const scale = isPrice ? price : profit;
    const { height, y } = scale;
    const label = isPrice ? tr("Daily candles", "日 K 线") : tr("Cumulative P&L", "累计盈亏");
    return (
      <svg
        className={isPrice ? "tape" : "pnl-chart"}
        viewBox={"0 0 " + width + " " + (height + 20)}
        width="100%"
        height={height + 20}
        tabIndex={0}
        role="slider"
        aria-label={label}
        aria-valuemin={1}
        aria-valuemax={last + 1}
        aria-valuenow={selected + 1}
        aria-valuetext={valueText}
        onPointerDown={point}
        onPointerMove={point}
        onKeyDown={(e) => {
          const target: Record<string, number> = {
            ArrowRight: selected + 1,
            ArrowUp: selected + 1,
            ArrowLeft: selected - 1,
            ArrowDown: selected - 1,
            Home: 0,
            End: last,
          };
          if (Object.hasOwn(target, e.key)) {
            e.preventDefault();
            jump(target[e.key]);
          }
        }}
      >
        <Grid width={width} bars={bars} axis={axis} scale={scale} />
        <line
          className="day-pointer"
          x1={mid}
          x2={mid}
          y1={2}
          y2={height}
          stroke="var(--blue)"
          strokeDasharray="3 3"
        />
        {isPrice ? (
          <>
            <PriceBars bars={bars} axis={axis} scale={price} />
            <rect
              x={mid - Math.min(8, axis.step / 2)}
              width={Math.min(16, axis.step)}
              y={1}
              height={height - 2}
              fill="var(--blue)"
              opacity=".09"
            />
            {current.trades.map((fill, i) => (
              <Marker key={i} bar={current} fill={fill} mid={mid} y={y} compact={false} selected />
            ))}
          </>
        ) : (
          pnl &&
          path && (
            <>
              <defs>
                <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor={color} stopOpacity=".16" />
                  <stop offset="1" stopColor={color} stopOpacity=".01" />
                </linearGradient>
              </defs>
              <path
                d={path + " L" + axis.x(count - 1) + " " + height + " H" + axis.x(0) + "Z"}
                fill={"url(#" + gradient + ")"}
              />
              <path d={path} fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" />
              <circle
                cx={mid}
                cy={y(pnl[selected])}
                r="4.5"
                fill={color}
                stroke="white"
                strokeWidth="1.5"
              />
            </>
          )
        )}
      </svg>
    );
  }
  return (
    <section className="trade-chart" ref={root}>
      <div className="line trade-heading">
        <b>{date(current)}</b>
        {pnl && (
          <span>
            {tr("Cumulative P&L", "累计盈亏")}{" "}
            <strong className={pnl[selected] < 0 ? "neg" : "pos"}>
              {money(pnl[selected], true)}
            </strong>
          </span>
        )}
        {last >= 32 && (
          <button
            className="icon-btn"
            type="button"
            aria-label={
              start === undefined ? tr("Zoom in", "放大") : tr("Show full period", "显示全部")
            }
            onClick={() =>
              pan(start === undefined ? Math.max(0, Math.min(last - 31, selected - 16)) : undefined)
            }
          >
            {start === undefined ? <ZoomIn /> : <ZoomOut />}
          </button>
        )}
      </div>
      {pnl && plot(false)}
      <div className="ohlc">
        <b>
          {symbol} · {tr("Daily candles", "日 K 线")}
        </b>
        {(["open", "high", "low", "close"] as const).map((key, i) => (
          <span key={key}>
            {tr(["O", "H", "L", "C"][i], ["开", "高", "低", "收"][i])} {current[key].toFixed(2)}
          </span>
        ))}
      </div>
      {plot(true)}
      {start !== undefined && (
        <input
          className="pan-chart"
          type="range"
          min={0}
          max={candles.length - count}
          value={first}
          aria-label={tr("Move chart window", "移动图表窗口")}
          onChange={(e) => {
            const n = Number(e.target.value);
            pan(n);
            select(n + selected - first);
          }}
        />
      )}
      <div className="line trade-selection">
        <div aria-live="polite">
          {current.trades.map((fill, i) => (
            <div key={i} className={fill.side === "buy" ? "pos" : "neg"}>
              {date(current)} · {details(fill)}
            </div>
          ))}
          {!current.trades.length && <small>{tr("No fills on this day", "当日无成交")}</small>}
        </div>
        <div className="actions">
          <button
            type="button"
            className="icon-btn"
            aria-label={tr("Previous trade day", "上一个成交日")}
            disabled={prev < 0}
            onClick={() => jump(prev)}
          >
            <ChevronLeft />
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label={tr("Next trade day", "下一个成交日")}
            disabled={next < 0}
            onClick={() => jump(next)}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
    </section>
  );
}
