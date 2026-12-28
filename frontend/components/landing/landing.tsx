import { useEffect, useRef, useState } from "react";
import {
  ArrowDown, ArrowRight, ArrowUpRight, FlaskConical, Globe2, Maximize2, Radio, ShieldCheck,
  Sparkles, X,
} from "lucide-react";
import { Mark } from "../shared/art";
import "./landing.css";

function Brand() {
  return <span className="lp-brand"><Mark size={36} />PingAI</span>;
}

// Decorative price trace. It has no price scale and represents no instrument.
function Trace() {
  const points = [72, 68, 81, 65, 61, 40, 51, 44, 52, 34, 22, 39, 58, 48, 55, 36, 21, 28, 11];
  return (
    <svg className="lp-trace" viewBox="0 0 305 105" aria-hidden="true">
      <path d="M0 34H305M151 0V105" stroke="currentColor" strokeDasharray="2 5" />
      {points.slice(1).map((y, i) => {
        const prev = points[i];
        return (
          <g key={i} transform={`translate(${8 + 17 * i},0)`} stroke="currentColor">
            <path d={`M0 ${Math.min(prev, y) - 6}V${Math.max(prev, y) + 6}`} />
            <rect x="-3" y={Math.min(prev, y)} width="6" height={Math.abs(prev - y)}
              fill={prev > y ? "currentColor" : "transparent"} rx="1" />
          </g>
        );
      })}
    </svg>
  );
}

export function Landing({ chinese, researchOnly }: { chinese: boolean; researchOnly: boolean }) {
  const [zh, setZh] = useState(chinese);
  const tr = (en: string, cn: string) => zh ? cn : en;
  const [index, select] = useState(0);
  const preview = useRef<HTMLElement>(null);
  const viewer = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    try {
      const saved = localStorage.getItem("pingai-landing-language");
      if (saved && !location.hash) setZh(saved === "zh-CN");
    } catch { /* Language switching also works without storage. */ }
  }, []);
  useEffect(() => {
    if (location.hash) return;
    document.documentElement.lang = zh ? "zh-CN" : "en";
    document.title = zh ? "PingAI · 用 AI 研究市场" : "PingAI · Market research with AI";
  }, [zh]);
  const views = [
    {
      id: "ai", icon: Sparkles, label: tr("AI Workspace", "AI 工作区"),
      text: tr("Ask about a market move, then turn your idea into rules you can test.",
        "从一次市场波动问起，和 AI 一起把想法写成可以验证的规则。"),
    },
    {
      id: "signals", icon: Radio, label: tr("Signals", "信号"),
      text: tr("Set a price alert in chat. Pause or resume monitoring from the board.",
        "在对话里设置价格提醒，随时在看板上暂停或恢复监控。"),
    },
    {
      id: "ideas", icon: FlaskConical, label: tr("Experiments", "实验"),
      text: tr("Check a hypothesis against historical data or backtest a strategy over a period you choose.",
        "选择时间区间，用历史数据验证想法，或回测策略。"),
    },
  ];
  const active = views[index];
  const open = tr("Open workspace", "进入工作区");
  const expand = tr("Enlarge preview", "放大预览");
  const sample = tr("Example workspace", "示例工作区");
  const shot = (
    <img key={active.id} width={2160} height={1260} alt={active.label + " · " + active.text}
      src={`/landing/${active.id}-${zh ? "zh" : "en"}.webp`} />
  );
  return (
    <div data-landing="" lang={zh ? "zh-CN" : "en"}>
      <div className="lp-horizon" aria-hidden="true"><Trace /><Trace /></div>
      <header className="lp-head">
        <Brand />
        <button className="lp-language" onClick={() => {
          setZh(!zh);
          try { localStorage.setItem("pingai-landing-language", zh ? "en" : "zh-CN"); } catch {}
        }}><Globe2 size={17} />{tr("中文", "English")}</button>
        <a href="#overview">{open}<ArrowUpRight size={16} /></a>
      </header>
      <main>
        <section className="lp-intro">
          <h1>{zh ? <>用 <em>AI</em> 研究市场</> : <>Explore markets <em>with AI.</em></>}</h1>
          <p>{zh
            ? <>从一个问题开始，跟踪价格变化，<br />用历史数据验证策略。</>
            : "Ask a question, track price moves and test strategies against historical data. All in one workspace."}</p>
          <div>
            <a className="lp-primary" href="#overview" data-enter-workspace="">{open}<ArrowRight size={18} /></a>
            <button onClick={() => {
              preview.current?.focus({ preventScroll: true });
              preview.current?.scrollIntoView({
                behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
              });
            }}>{tr("Explore product", "产品预览")}<ArrowDown size={16} /></button>
          </div>
        </section>
        <section ref={preview} className="lp-showcase" tabIndex={-1} aria-label={sample}>
          <div className="lp-switch" role="group" aria-label={tr("Product preview", "产品预览")}>
            {views.map(({ id, label, icon: Icon }, i) => (
              <button key={id} aria-pressed={index === i} onClick={() => select(i)}>
                <Icon size={17} />{label}
              </button>
            ))}
          </div>
          <figure>
            <button className="lp-shot" aria-label={expand} onClick={() => viewer.current?.showModal()}>
              {shot}<span><Maximize2 size={17} /></span>
            </button>
            <figcaption aria-live="polite"><span>{sample}</span>{active.text}</figcaption>
          </figure>
          <dialog ref={viewer} aria-label={active.label} onClick={(e) => {
            if (e.target === e.currentTarget) viewer.current?.close();
          }}>
            <button aria-label={tr("Close", "关闭")} onClick={() => viewer.current?.close()}><X size={20} /></button>
            {shot}
          </dialog>
        </section>
        <section className="lp-boundary">
          <ShieldCheck size={28} />
          <div>
            <h2>{researchOnly ? tr("Research only", "仅限研究") : tr("Testnet only", "仅限测试网")}</h2>
            <p>{researchOnly
              ? tr("This workspace supports research and backtests. Trading and wallet connections are disabled. Backtests cannot predict future returns.",
                "此工作区支持研究与回测，未开放钱包连接与交易。回测结果无法预测未来收益。")
              : tr("Backtests use historical data. Tracking and automated strategies start only after you confirm. Orders go to Hyperliquid Testnet only.",
                "回测使用历史数据。条件跟踪和自动策略仅在你确认后启动，订单只发送至 Hyperliquid 测试网。")}</p>
          </div>
          <a className="lp-primary" href="#overview">{open}<ArrowRight size={18} /></a>
        </section>
      </main>
    </div>
  );
}
