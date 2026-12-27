import { useEffect, useState, useDeferredValue, useMemo, type ReactNode } from "react";
import { marked, type MarkedToken, type Token, type Tokens } from "marked";
import type { Progress, createPreview } from "../lib/sessions";
import { useText } from "./language";

// Use the lexer only. Do not load images, parse HTML or spread token attributes into the DOM.
function render(tokens: Token[], depth = 0): ReactNode {
  if (depth > 25) return null;
  const children = (items: Token[]) => render(items, depth + 1);
  return (tokens as MarkedToken[]).map((t, i) => {
    switch (t.type) {
      case "text":
        return t.tokens ? children(t.tokens) : t.text;
      case "image":
      case "escape":
        return t.text;
      case "br":
        return <br key={i} />;
      case "hr":
        return <hr key={i} />;
      case "strong":
        return <strong key={i}>{children(t.tokens)}</strong>;
      case "em":
        return <em key={i}>{children(t.tokens)}</em>;
      case "del":
        return <del key={i}>{children(t.tokens)}</del>;
      case "codespan":
        return <code key={i}>{t.text}</code>;
      case "code":
        return (
          <pre key={i} tabIndex={0}>
            <code>{t.text}</code>
          </pre>
        );
      case "heading": {
        const Tag = t.depth === 1 ? "h2" : t.depth === 2 ? "h3" : "h4";
        return <Tag key={i}>{children(t.tokens)}</Tag>;
      }
      case "paragraph":
        return <p key={i}>{children(t.tokens)}</p>;
      case "blockquote":
        return <blockquote key={i}>{children(t.tokens)}</blockquote>;
      case "list": {
        const Tag = t.ordered ? "ol" : "ul";
        return (
          <Tag key={i} start={typeof t.start === "number" ? t.start : undefined}>
            {t.items.map((item, j) => (
              <li key={j}>{children(item.tokens)}</li>
            ))}
          </Tag>
        );
      }
      case "link": {
        const label = children(t.tokens);
        if (!/^https?:\/\//i.test(t.href) || !URL.canParse(t.href)) return label;
        return (
          <a key={i} href={t.href} target="_blank" rel="noopener noreferrer">
            {label}
          </a>
        );
      }
      case "table": {
        const row = (cells: Tokens.TableCell[], j: number) => (
          <tr key={j}>
            {cells.map((cell, k) => {
              const Cell = cell.header ? "th" : "td";
              return (
                <Cell key={k} style={{ textAlign: cell.align ?? "left" }}>
                  {children(cell.tokens)}
                </Cell>
              );
            })}
          </tr>
        );
        return (
          <div className="answer-table" tabIndex={0} key={i}>
            <table>
              <thead>{row(t.header, 0)}</thead>
              <tbody>{t.rows.map(row)}</tbody>
            </table>
          </div>
        );
      }
      default:
        return null;
    }
  });
}

export function Answer({ text }: { text: string }) {
  const value = useDeferredValue(text);
  const formatted = useMemo(() => {
    try {
      return render(marked.lexer(value, { gfm: true, breaks: true }));
    } catch {
      return <p>{value}</p>;
    }
  }, [value]);
  return <div className="answer">{formatted}</div>;
}

const labels = {
  research: ["Research", "检索资料"],
  market: ["Market data", "查询行情"],
  account: ["Account", "查询账户"],
  experiment: ["Experiment check", "实验检查"],
  monitor: ["Monitoring check", "跟踪检查"],
  memory: ["Memory check", "记忆检查"],
  review: ["Review", "复核请求"],
} as const;

type Live = ReturnType<typeof createPreview>;
function Duration({ ms }: { ms: number }) {
  const tr = useText();
  const seconds = Math.floor(ms / 1000),
    m = Math.floor(seconds / 60);
  return (
    <span className="process-time">
      {m > 0 && m + tr("m ", "分 ")}
      {seconds % 60}
      {tr("s", "秒")}
    </span>
  );
}

function Elapsed({ live }: { live: Live }) {
  const [ms, set] = useState(live.elapsed);
  useEffect(() => {
    const timer = setInterval(() => set(live.elapsed()), 1000);
    return () => clearInterval(timer);
  }, [live]);
  return <Duration ms={ms} />;
}

export function Steps({
  steps = [],
  live,
  durationMs,
}: {
  steps?: Progress[];
  live?: Live;
  durationMs?: number;
}) {
  const tr = useText();
  const counts = new Map<Progress["stage"], number>();
  for (const { stage } of steps)
    if (Object.hasOwn(labels, stage)) counts.set(stage, (counts.get(stage) ?? 0) + 1);
  if (!live && !counts.size && durationMs == null) return null;
  const active = steps.findLast((s) => s.status === "start" && counts.has(s.stage));
  const label = (stage: Progress["stage"]) => {
    const [en, zh] = labels[stage];
    return tr(en, zh);
  };
  const title = live
    ? active
      ? label(active.stage)
      : tr("Responding", "正在回复")
    : counts.size === 1
      ? label([...counts.keys()][0])
      : counts.size
        ? tr(counts.size + " steps", counts.size + " 项步骤")
        : tr("Response time", "回复用时");
  const timing = live ? (
    <Elapsed live={live} />
  ) : durationMs != null ? (
    <Duration ms={durationMs} />
  ) : null;
  const line = (
    <>
      <i aria-hidden="true" />
      <span aria-live={live ? "polite" : undefined}>{title}</span>
      {timing}
    </>
  );
  const cls = "answer-steps" + (live ? " pending-steps" : "");
  if (!counts.size || (counts.size === 1 && !live && steps.length === 1))
    return <div className={cls}>{line}</div>;
  return (
    <details className={cls}>
      <summary>
        {line}
        <span className="step-chevron" aria-hidden="true">
          ›
        </span>
      </summary>
      <ol>
        {[...counts].map(([stage, n]) => (
          <li key={stage}>
            {label(stage)}
            {n > 1 && " ×" + n}
          </li>
        ))}
      </ol>
    </details>
  );
}
