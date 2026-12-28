import { useEffect, useRef, useState } from "react";
import {
  ArrowDown, ArrowUpRight, FlaskConical, Globe2, Maximize2, Radio, ShieldCheck,
  Sparkles, X,
} from "lucide-react";
import { Mark } from "../shared/art";
import "./landing.css";

function Brand() {
  return <span className="lp-brand"><Mark size={34} />PingAI</span>;
}

// Custom display lettering. Keep the accessible heading independent of the artwork.
function Wordmark() {
  return (
    <svg viewBox="0 0 674 126" fill="currentColor" fillRule="evenodd" aria-hidden="true">
      <path d="M0 3H84Q134 3 134 49Q134 95 84 95H49V123H0ZM49 36V62H69Q85 62 85 49Q85 36 69 36Z" />
      <path d="M139 3H188V123H139Z" />
      <path d="M196 3H245L286 61V3H332V123H284L242 65V123H196Z" />
      <path d="M484 56H411V81H433Q430 93 413 93Q389 93 389 63Q389 33 413 33Q430 33 433 47H483Q477 0 413 0Q338 0 338 63Q338 126 413 126Q484 126 484 62Z" />
      <path d="M474 123L515 3H581L619 123H568L564 106H528L523 123ZM535 76H557L546 35Z" />
      <path d="M625 3H674V123H625Z" />
    </svg>
  );
}

export function Landing({ researchOnly }: { researchOnly: boolean }) {
  const [zh, setZh] = useState(false);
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
    document.title = "PingAI";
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
      <header className="lp-head">
        <Brand />
        <nav aria-label={tr("Homepage", "首页")}>
          <button className="lp-language" onClick={() => {
            setZh(!zh);
            try { localStorage.setItem("pingai-landing-language", zh ? "en" : "zh-CN"); } catch {}
          }}><Globe2 size={17} />{tr("中文", "English")}</button>
          <button className="lp-explore" onClick={() => {
            preview.current?.focus({ preventScroll: true });
            preview.current?.scrollIntoView({
              behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
            });
          }}>{tr("Product preview", "产品预览")}<ArrowDown size={16} /></button>
        </nav>
      </header>
      <main>
        <section className="lp-intro">
          <h1 aria-label="PingAI"><Wordmark /></h1>
          <a className="lp-primary" href="#overview" data-enter-workspace="">
            {open}<ArrowUpRight />
          </a>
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
        <footer className="lp-boundary">
          <ShieldCheck size={28} />
          <div>
            <h2>{researchOnly ? tr("Research only", "仅限研究") : tr("Testnet only", "仅限测试网")}</h2>
            <p>{researchOnly
              ? tr("This workspace supports research and backtests. Trading and wallet connections are disabled. Backtests cannot predict future returns.",
                "此工作区支持研究与回测，未开放钱包连接与交易。回测结果无法预测未来收益。")
              : tr("Backtests use historical data. Tracking and automated strategies start only after you confirm. Orders go to Hyperliquid Testnet only.",
                "回测使用历史数据。条件跟踪和自动策略仅在你确认后启动，订单只发送至 Hyperliquid 测试网。")}</p>
          </div>
          <a className="lp-primary" href="#overview">{open}<ArrowUpRight size={18} /></a>
        </footer>
      </main>
    </div>
  );
}
