import { useDeferredValue, useMemo, type ReactNode } from "react";
import { marked, type MarkedToken, type Token, type Tokens } from "marked";
import type { Progress } from "../lib/sessions";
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

export function Steps({ steps, pending = false }: { steps?: Progress[]; pending?: boolean }) {
  const tr = useText();
  if (!steps?.length) return null;
  return (
    <div className="answer-steps" role="status">
      <span>{tr("Tool steps", "工具步骤")}</span>
      {steps.map(({ stage, status }, i) => {
        if (!Object.hasOwn(labels, stage)) return null;
        const [en, zh] = labels[stage];
        return (
          <span key={i}>
            {tr(en, zh)}
            {status === "start" &&
              (pending ? tr(" · In progress", " · 进行中") : tr(" · Started", " · 已开始"))}
          </span>
        );
      })}
    </div>
  );
}
