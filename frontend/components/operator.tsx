import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowUp, Check, Minus, MousePointer2, Sparkles, Square, X } from "lucide-react";
import { parseCommand, type Command } from "../lib/commands";
import { interpret, marketOf, type Market } from "../lib/demo";
import type { Studio } from "../lib/studio";
import { drive } from "../lib/ui-driver";
import { useText } from "./language";

type Request = { command: Command };
type Reply = { text: string; steps: string[]; result?: string };
export function Operator({
  data,
  selected,
  record,
  dispatch,
}: {
  dispatch: (action: () => void) => void;
  data: Studio;
  selected: Market[];
  record: (name: string, detail: string) => void;
}) {
  const tr = useText();
  const [host, mount] = useState<Element | null>(null);
  const [open, show] = useState(false);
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
    let outcome = tr("AI action completed", "AI 操作完成");
    const steps: string[] = [];
    try {
      result = await drive(command, data, ac.signal, tr, dispatch, (step) => {
        steps.push(step);
        change((x) => ({ ...x, steps: [...steps] }));
      });
    } catch (error) {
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
    change((x) => ({ ...x, result }));
    const target = steps.at(-1);
    record(target ? outcome + " · " + target : outcome, [...steps, result].join(" → "));
    if (steps.length && document.querySelector("dialog[open]")) show(false);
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
  const symbol = selected[0] === "stocks" ? "NVDA" : "BTC";
  const examples = [
    tr("Open GOOGL experiment", "打开谷歌实验"),
    tr("Show " + symbol + " 30D chart", "查看 " + symbol + " 30 天走势"),
    tr("Open activity", "打开操作记录"),
    tr("Backtest: buy GOOGL on a 3% drop", "回测：谷歌下跌 3% 就买入"),
    tr("Open settings", "打开设置"),
  ];
  return createPortal(
    <div
      className={"operator" + (modal ? " in-dialog" : "")}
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
          <div className="line operator-head">
            <MousePointer2 size={17} />
            <b>{tr("Workspace assistant", "全局助手")}</b>
            <button className="icon-btn" aria-label={tr("Minimize", "收起")} onClick={() => show(false)}>
              <Minus size={17} />
            </button>
          </div>
          <div className="operator-history" aria-live="polite">
            <small>
              {tr(
                "Local demo · I can navigate and fill forms. You review sensitive actions.",
                "本地演示 · 我可以切换页面和填写表单，敏感操作由你确认。",
              )}
            </small>
            {!history.length && (
              <div className="quick-asks">
                {examples.map((q) => (
                  <button key={q} onClick={() => submit(q)}>
                    {q}
                  </button>
                ))}
              </div>
            )}
            {history.map(({ text, steps, result }, i) => (
              <div key={i}>
                <div className="question">{text}</div>
                {steps.map((s, n) => (
                  <small key={n}>{s}</small>
                ))}
                {result && <p>{result}</p>}
              </div>
            ))}
            <div ref={tail} />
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
                rows={1}
                autoFocus
                value={input}
                maxLength={1500}
                aria-label={tr("Workspace command", "全局操作指令")}
                placeholder={tr("What should I do?", "希望我做什么？")}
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
        </section>
      ) : (
        <button
          className="ai-launcher"
          aria-label={tr("Workspace assistant", "全局助手")}
          onClick={() => show(true)}
        >
          <Sparkles size={21} />
          {busy ? tr("Running", "执行中") : "AI"}
        </button>
      )}
    </div>,
    host,
  );
}
