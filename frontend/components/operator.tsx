import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  ArrowUp,
  Check,
  Minus,
  MousePointer2,
  SquarePen,
  ChartLine,
  FlaskConical,
  ArrowUpRight,
  Settings2,
  Activity,
  Square,
  X,
  Circle,
  LoaderCircle,
} from "lucide-react";
import { parseCommand, type Command } from "../lib/commands";
import { interpret, marketOf, type Market } from "../lib/demo";
import type { Studio } from "../lib/studio";
import { drive } from "../lib/ui-driver";
import { Mark } from "./art";
import { useText } from "./language";

type Request = { command: Command };
type Reply = { text: string; steps: string[]; result?: string; failed?: boolean };
export function Operator({
  data,
  selected,
  context,
  record,
  dispatch,
}: {
  dispatch: (action: () => void) => void;
  data: Studio;
  selected: Market[];
  context: string;
  record: (name: string, detail: string) => void;
}) {
  const tr = useText();
  const [host, mount] = useState<Element | null>(null);
  const [open, show] = useState(false);
  const [pos, move] = useState<{ left: number; top: number }>();
  const [launcher, place] = useState<{ left: number; top: number }>();
  const grab = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const dragged = useRef(false);
  const drag = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => {
    const reset = () => {
      move(undefined);
      place(
        (last) =>
          last && {
            left: Math.min(last.left, innerWidth - 62),
            top: Math.min(last.top, innerHeight - 62),
          },
      );
    };
    window.addEventListener("resize", reset);
    return () => window.removeEventListener("resize", reset);
  }, []);
  const [input, set] = useState("");
  const [pending, confirm] = useState<Request>();
  const [history, update] = useState<Reply[]>([]);
  const [busy, run] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const tail = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const sync = () => mount(document.querySelector("dialog[open]") ?? document.body);
    const observer = new MutationObserver(sync);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["open"],
    });
    sync();
    return () => {
      observer.disconnect();
      controller.current?.abort();
    };
  }, []);
  useEffect(() => {
    tail.current?.scrollIntoView({ block: "nearest" });
  }, [history, open, host]);
  function reply(text: string, result?: string) {
    update((h) => [...h.slice(-19), { text, steps: [], result }]);
  }
  function change(fn: (item: Reply) => Reply) {
    update((h) => h.map((x, i) => (i === h.length - 1 ? fn(x) : x)));
  }
  async function execute({ command }: Request) {
    if (controller.current) return;
    confirm(undefined);
    run(true);
    const ac = new AbortController();
    controller.current = ac;
    let result: string;
    let failed = false;
    let outcome = tr("AI action completed", "AI 操作完成");
    const steps: string[] = [];
    try {
      result = await drive(command, data, ac.signal, tr, dispatch, (step) => {
        steps.push(step);
        change((x) => ({ ...x, steps: [...steps] }));
      });
    } catch (error) {
      failed = true;
      result = ac.signal.aborted
        ? tr("Stopped. Completed steps are kept.", "已停止，已完成的步骤会保留。")
        : error instanceof Error
          ? error.message
          : tr("Action failed", "操作失败");
      outcome = ac.signal.aborted
        ? tr("AI action stopped", "AI 操作已停止")
        : tr("AI action interrupted", "AI 操作中断");
    } finally {
      run(false);
      controller.current = null;
    }
    change((x) => ({ ...x, result, failed }));
    const target = steps.at(-1);
    record(target ? outcome + " · " + target : outcome, [...steps, result].join(" → "));
  }
  function submit(text: string) {
    if (!text || busy || pending) return;
    set("");
    const symbol = interpret(text).asset;
    const command = parseCommand(text, symbol);
    if (!command) {
      reply(
        tr("Request not recognized", "未识别请求"),
        tr(
          "Try opening a page, showing a chart, saving a note or drafting a signal or experiment. Don’t enter credentials.",
          "可以打开页面、查看曲线、记笔记或起草信号和实验。请勿输入密钥。",
        ),
      );
      record(tr("Unsupported AI action", "暂不支持的 AI 操作"), tr("No action taken.", "未执行操作。"));
      return;
    }
    if (
      (command.kind === "chart" || command.kind === "watch") &&
      !selected.includes(marketOf(command.symbol))
    ) {
      const reason = tr("Select this market in Profile first.", "请先在个人资料中关注该市场。");
      reply(text, reason);
      record(tr("AI action interrupted", "AI 操作中断"), reason);
      return;
    }
    reply(text);
    if (command.kind === "note" || command.kind === "watch") confirm({ command });
    else void execute({ command });
  }
  if (!host) return null;
  const modal = host !== document.body;
  const anchor = open
    ? (pos ??
      (launcher && {
        left: Math.max(12, Math.min(launcher.left, innerWidth - 396)),
        top: Math.max(12, Math.min(launcher.top, innerHeight - 610)),
      }))
    : launcher;
  const symbol = selected[0] === "stocks" ? "NVDA" : "BTC";
  const suggestions = [FlaskConical, ChartLine, Activity, FlaskConical, Settings2];
  const examples = [
    tr("Open GOOGL experiment", "打开谷歌实验"),
    tr("Show " + symbol + " 30D chart", "查看 " + symbol + " 30 天走势"),
    tr("Open activity", "打开操作记录"),
    tr("Backtest: buy GOOGL on a 3% drop", "回测：谷歌下跌 3% 就买入"),
    tr("Open settings", "打开设置"),
  ];
  return createPortal(
    <div
      className={"operator" + (modal ? " in-dialog" : "") + (open ? " floating" : "")}
      style={anchor && (!modal || !open) ? { ...anchor, bottom: "auto" } : undefined}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          e.preventDefault();
          e.stopPropagation();
          show(false);
        }
      }}
    >
      {open ? (
        <section className="operator-panel" aria-label={tr("Workspace controls", "工作区操作")}>
          <div
            className="line operator-head"
            onPointerDown={(e) => {
              if (modal || e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
              const r = e.currentTarget.getBoundingClientRect();
              drag.current = { x: e.clientX - r.left, y: e.clientY - r.top };
              e.currentTarget.setPointerCapture(e.pointerId);
            }}
            onLostPointerCapture={() => (drag.current = null)}
            onPointerMove={(e) => {
              if (!drag.current || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
              const r = e.currentTarget.parentElement!.getBoundingClientRect();
              move({
                left: Math.min(innerWidth - r.width - 12, Math.max(12, e.clientX - drag.current.x)),
                top: Math.min(innerHeight - r.height - 12, Math.max(12, e.clientY - drag.current.y)),
              });
            }}
          >
            <Mark size={23} />
            <b>PingAI</b>
            <small>{tr("Assistant", "助手")}</small>
            <button
              className="icon-btn"
              disabled={busy || !!pending || (!history.length && !input)}
              title={tr("New conversation", "新对话")}
              aria-label={tr("New conversation", "新对话")}
              onClick={() => {
                update([]);
                set("");
              }}
            >
              <SquarePen size={17} />
            </button>
            <button
              className="icon-btn"
              title={tr("Close panel", "收起面板")}
              aria-label={tr("Minimize", "收起")}
              onClick={() => show(false)}
            >
              <Minus size={18} />
            </button>
          </div>
          <div className="operator-history" aria-live="polite">
            {!history.length && (
              <div className="dock-intro">
                <Mark size={40} />
                <h2>{tr("How can I help?", "想让我帮你做什么？")}</h2>
                <p>
                  {tr(
                    "I can open a chart, draft an experiment or update your watchlist.",
                    "我可以帮你查看行情、起草实验或调整自选。",
                  )}
                </p>
                <div className="quick-asks">
                  {examples.map((q, i) => {
                    const Icon = suggestions[i];
                    return (
                      <button key={q} onClick={() => submit(q)}>
                        <Icon size={16} />
                        <span>{q}</span>
                        <ArrowUpRight size={15} />
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
            {history.map(({ text, steps, result, failed }, i) => (
              <article key={i}>
                <div className="question">{text}</div>
                {!!steps.length && (
                  <ol className="operator-steps">
                    {steps.map((s, n) => {
                      const last = n === steps.length - 1;
                      return (
                        <li key={n}>
                          {last && !result ? (
                            <LoaderCircle className="step-spin" size={14} />
                          ) : last && failed ? (
                            <Circle size={12} />
                          ) : (
                            <Check size={14} />
                          )}
                          <span>{s}</span>
                        </li>
                      );
                    })}
                  </ol>
                )}
                {result && (
                  <div className="op-result">
                    <Mark size={18} />
                    <p>{result}</p>
                  </div>
                )}
              </article>
            ))}
            <div ref={tail} />
          </div>
          <div className="dock-bottom">
            <div className="dock-context">
              <MousePointer2 size={14} />
              <span>{modal ? host.getAttribute("aria-label") : context}</span>
            </div>
            {pending ? (
              <div className="confirm-action">
                <p>
                  {pending.command.kind === "watch"
                    ? (pending.command.follow
                        ? tr("Add to watchlist?", "加入自选？")
                        : tr("Remove from watchlist?", "移出自选？")) +
                      " " +
                      pending.command.symbol
                    : tr("Save this note?", "保存这条笔记？")}
                </p>
                <div className="actions">
                  <button
                    className="secondary"
                    onClick={() => {
                      confirm(undefined);
                      change((x) => ({ ...x, result: tr("Cancelled", "已取消") }));
                      record(
                        tr("AI action cancelled", "已取消 AI 操作"),
                        tr("No action taken.", "未执行操作。"),
                      );
                    }}
                  >
                    <X />
                    {tr("Cancel")}
                  </button>
                  <button className="primary" onClick={() => execute(pending)}>
                    <Check />
                    {tr("Confirm", "确认")}
                  </button>
                </div>
              </div>
            ) : busy ? (
              <button className="secondary" onClick={() => controller.current?.abort()}>
                <Square />
                {tr("Stop", "停止")}
              </button>
            ) : (
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  submit(input.trim());
                }}
              >
                <textarea
                  rows={2}
                  autoFocus
                  value={input}
                  maxLength={1500}
                  aria-label={tr("Workspace command", "全局操作指令")}
                  placeholder={tr("Ask PingAI to do something…", "告诉我你想做什么…")}
                  onChange={(e) => set(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      e.currentTarget.form?.requestSubmit();
                    }
                  }}
                />
                <button disabled={!input.trim()} aria-label={tr("Run command", "执行指令")}>
                  <ArrowUp size={18} />
                </button>
              </form>
            )}
            <small className="dock-note">
              {tr("Local demo · You confirm sensitive actions", "本地演示 · 敏感操作由你确认")}
            </small>
          </div>
        </section>
      ) : (
        <button
          className={"ai-launcher" + (busy ? " running-task" : "")}
          title={tr("Open PingAI", "打开 PingAI")}
          aria-label={tr("Workspace assistant", "全局助手")}
          onPointerDown={(e) => {
            if (e.button !== 0 || !e.isPrimary) return;
            const rect = e.currentTarget.parentElement!.getBoundingClientRect();
            grab.current = { x: e.clientX, y: e.clientY, left: rect.left, top: rect.top };
            dragged.current = false;
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            const start = grab.current;
            if (!start || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
            const dx = e.clientX - start.x,
              dy = e.clientY - start.y;
            if (!dragged.current && Math.hypot(dx, dy) < 5) return;
            dragged.current = true;
            place({
              left: Math.max(
                12,
                Math.min(innerWidth - e.currentTarget.offsetWidth - 12, start.left + dx),
              ),
              top: Math.max(
                12,
                Math.min(innerHeight - e.currentTarget.offsetHeight - 12, start.top + dy),
              ),
            });
          }}
          onLostPointerCapture={() => {
            grab.current = null;
          }}
          onClick={(e) => {
            if (e.detail && dragged.current) return;
            move(undefined);
            show(true);
          }}
        >
          <Mark size={27} />
        </button>
      )}
    </div>,
    host,
  );
}
