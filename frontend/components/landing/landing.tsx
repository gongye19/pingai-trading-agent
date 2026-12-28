import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUpRight, Globe2, ShieldCheck } from "lucide-react";
import { ProductPreview, screens } from "./product-preview";
import { Wordmark } from "../shared/art";
import "./landing.css";

export function Landing({ researchOnly }: { researchOnly: boolean }) {
  const [zh, setZh] = useState(false);
  const tr = (en: string, cn: string) => zh ? cn : en;
  const preview = useRef<HTMLElement>(null);
  const [index, select] = useState(0);
  const pageState = useRef<Record<string, unknown> | null>(null);
  function rememberPreview() {
    const state = history.state ?? pageState.current;
    history.replaceState({ ...state, landing: { index, y: window.scrollY } }, "");
  }
  useLayoutEffect(() => {
    // Hash-only entries can have null state. Keep this document's router
    // metadata so Back doesn't reload the page before restoring the preview.
    pageState.current ??= history.state;
    if (location.hash) return;
    // Activity has made the full landing page measurable again. An explicit
    // return from the sidebar creates a new entry without a saved position.
    const saved = history.state?.landing;
    if (Number.isInteger(saved?.index) && screens[saved.index]) select(saved.index);
    window.scrollTo(0, Number.isFinite(saved?.y) ? saved.y : 0);
  }, []);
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
  const open = tr("Open workspace", "进入工作区");
  return (
    <div data-landing="" lang={zh ? "zh-CN" : "en"}>
      <header className="lp-head">
        <span className="lp-brand" role="img" aria-label="PingAI">
          <Wordmark width={103} />
        </span>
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
          <a className="lp-primary" href="#overview" onClick={rememberPreview} data-enter-workspace="">
            {open}<ArrowUpRight />
          </a>
        </section>
        <ProductPreview ref={preview} zh={zh} index={index} select={select} />
        <footer className="lp-boundary">
          <ShieldCheck size={28} />
          <div>
            <h2>{researchOnly ? tr("Research only", "仅限研究") : tr("Testnet only", "仅限测试网")}</h2>
            <p>{researchOnly
              ? tr("Screenshots show the local edition. This site supports research and backtests only. Trading and wallets are disabled.",
                "截图来自本机版。本站仅支持研究与回测，未开放钱包连接与交易。")
              : tr("Backtests use historical data. Tracking and automated strategies start only after you confirm. Orders go to Hyperliquid Testnet only.",
                "回测使用历史数据。条件跟踪和自动策略仅在你确认后启动，订单只发送至 Hyperliquid 测试网。")}</p>
          </div>
          <a className="lp-primary" href="#overview" onClick={rememberPreview}>{open}<ArrowUpRight size={18} /></a>
        </footer>
      </main>
    </div>
  );
}
