import {
  ChevronLeft, ChevronRight, ChartCandlestick, LayoutGrid, Lightbulb, Maximize2, Sparkles, X,
} from "lucide-react";
import { useEffect, useRef, useState, type RefObject } from "react";

export const screens = [
  ["overview", LayoutGrid, "Overview", "首页", "Watchlist, market updates and signals", "自选行情、市场资讯与信号"],
  ["research", Sparkles, "Deep research", "深度研究", "NVDA, SOXX and QQQ analysis", "NVDA、SOXX 与 QQQ 对比分析"],
  ["backtest", ChartCandlestick, "Backtests", "策略回测", "180-day ETH backtest with P&L and trade markers", "ETH 180 天回测的盈亏与成交标记"],
  ["ideas", Lightbulb, "Ideas", "想法验证", "Questions and findings", "研究问题与验证结果"],
] as const;

export function ProductPreview({ zh, ref, index, select }: {
  zh: boolean;
  ref: RefObject<HTMLElement | null>;
  index: number;
  select: (index: number) => void;
}) {
  const [visible, reveal] = useState(false);
  // The first screen and hash deep links do not need full-resolution screenshots.
  useEffect(() => {
    if (visible) return;
    if (!ref.current || !("IntersectionObserver" in window)) {
      reveal(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.intersectionRatio >= 0.01) {
        reveal(true);
        observer.disconnect();
      }
    }, { threshold: 0.01 });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref, visible]);
  const viewer = useRef<HTMLDialogElement>(null);
  const tr = (en: string, cn: string) => zh ? cn : en;
  const label = (i: number) => screens[i][zh ? 3 : 2];
  const offset = (delta: number) => (index + delta + screens.length) % screens.length;
  const previous = offset(-1);
  const next = offset(1);

  const [direction, slide] = useState<"left" | "right">();
  const start = useRef<{ x: number; y: number } | null>(null);
  function change(i: number) {
    if (i === index) return;
    slide(i === previous || (i !== next && i < index) ? "right" : "left");
    select(i);
  }

  function image(i: number, decorative = false) {
    if (!visible) return null;
    return (
      <img
        key={screens[i][0]}
        src={`/landing/${screens[i][0]}.webp`}
        width={2160}
        height={1350}
        loading="lazy"
        decoding="async"
        alt={decorative ? "" : screens[i][zh ? 5 : 4]}
      />
    );
  }

  return (
    <section
      ref={ref}
      className="lp-showcase"
      data-slide={direction}
      tabIndex={-1}
      onTouchStart={e => {
        const touch = e.touches[0];
        start.current = e.touches.length === 1 ? { x: touch.clientX, y: touch.clientY } : null;
      }}
      onTouchEnd={e => {
        const origin = start.current;
        start.current = null;
        if (!origin || e.touches.length) return;
        const dx = e.changedTouches[0].clientX - origin.x;
        if (Math.abs(dx) > Math.max(48, 1.5 * Math.abs(e.changedTouches[0].clientY - origin.y)))
          change(dx < 0 ? next : previous);
      }}
      aria-label={tr("Product preview", "产品预览")}
      onKeyDown={(event) => {
        if (event.altKey || event.ctrlKey || event.metaKey) return;
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        const i = event.key === "ArrowLeft" ? previous : next;
        change(i);
        if (!viewer.current?.open)
          event.currentTarget.querySelectorAll<HTMLButtonElement>(".lp-switch button")[i]?.focus();
      }}
    >
      <div className="lp-switch" role="group" aria-label={tr("Choose a screen", "选择界面")}>
        {screens.map(([id, Icon], i) => (
          <button key={id} aria-pressed={index === i} onClick={() => change(i)}>
            <Icon size={17} />{label(i)}
          </button>
        ))}
      </div>
      <figure>
        <button className="lp-neighbor" aria-label={label(previous)} onClick={() => change(previous)}>
          {image(previous, true)}<span><ChevronLeft /></span>
        </button>
        <button
          className="lp-shot"
          aria-label={tr("Enlarge preview", "放大预览") + " · " + label(index)}
          onClick={() => viewer.current?.showModal()}
        >
          {image(index)}<span><Maximize2 size={17} /></span>
        </button>
        <button className="lp-neighbor" aria-label={label(next)} onClick={() => change(next)}>
          {image(next, true)}<span><ChevronRight /></span>
        </button>
      </figure>
      <dialog ref={viewer} aria-label={label(index)} onClick={(e) => {
        if (e.target === e.currentTarget) viewer.current?.close();
      }}>
        <button aria-label={tr("Close", "关闭")} onClick={() => viewer.current?.close()}>
          <X size={20} />
        </button>
        {image(index)}
      </dialog>
    </section>
  );
}
