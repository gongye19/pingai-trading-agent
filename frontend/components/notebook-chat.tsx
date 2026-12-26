import { useEffect, useRef, useState } from "react";
import { ArrowUp, BookOpen, SquarePen } from "lucide-react";
import type { Note } from "../lib/demo";
import { heading } from "../lib/notebook";
import { Mark } from "./art";
import { useText } from "./language";

export function NotebookChat({
  sources,
  open,
  write,
  add,
}: {
  sources: Note[];
  open: (n: Note) => void;
  write: (text: string) => void;
  add: () => void;
}) {
  const tr = useText();
  const [question, set] = useState(""),
    [messages, send] = useState<{ question: string; quotes: { note: Note; text: string }[] }[]>([]);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);
  function submit() {
    if (!question.trim() || !sources.length) return;
    const quotes = sources
      .map((note) => ({
        note,
        text:
          (note.excerpt || note.text).trim().slice(0, 340) +
          ((note.excerpt || note.text).trim().length > 340 ? "…" : ""),
      }))
      .filter((x) => x.text);
    send([...messages, { question: question.trim(), quotes }]);
    set("");
  }
  return (
    <section className="book-talk">
      <div className="line">
        <h2>{tr("Chat", "对话")}</h2>
        <small>{tr("Local preview", "本地预览")}</small>
      </div>
      <div className="book-scroll">
        {!messages.length && (
          <div className="book-intro">
            <Mark size={40} />
            <h2>{tr("What would you like to explore?", "想从这些资料里了解什么？")}</h2>
            <p>
              {tr(
                "Choose notes or sources on the left. This preview shows excerpts from your selection.",
                "在左侧勾选笔记或资料。当前预览仅展示所选内容的摘录。",
              )}
            </p>
            {sources.length ? (
              [
                tr("Which assumptions should I test?", "哪些假设值得验证？"),
                tr("What evidence challenges my view?", "有哪些证据与我的判断相反？"),
              ].map((q) => (
                <button key={q} onClick={() => set(q)}>
                  {q}
                </button>
              ))
            ) : (
              <button onClick={add}>{tr("Add source", "添加资料")}</button>
            )}
          </div>
        )}
        {messages.map((m, i) => (
          <article key={i}>
            <p className="book-bubble">{m.question}</p>
            <strong>
              <Mark size={19} />
              {tr("Selected excerpts", "所选资料摘录")}
            </strong>
            {m.quotes.map(({ note, text }, j) => (
              <div key={note.id}>
                <p>{text}</p>
                <button className="subtle" onClick={() => open(note)}>
                  <BookOpen size={14} />
                  {j + 1} · {heading(note)}
                </button>
              </div>
            ))}
            {!m.quotes.length && (
              <p>
                {tr(
                  "No readable text. Add a pasted excerpt to preview it here.",
                  "没有可读取的文本。可以粘贴原文进行预览。",
                )}
              </p>
            )}
            <button
              className="subtle"
              onClick={() => write([m.question, ...m.quotes.map((x) => x.text)].join("\n\n"))}
            >
              <SquarePen size={15} />
              {tr("Save as note", "保存为笔记")}
            </button>
          </article>
        ))}
        <div ref={bottom} />
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <textarea
          aria-label={tr("Ask about sources", "提问资料")}
          placeholder={
            sources.length
              ? tr("Ask about your sources…", "围绕所选资料提问…")
              : tr("Choose a source first", "请先勾选一条资料")
          }
          value={question}
          onChange={(e) => set(e.target.value)}
          rows={2}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <div className="line">
          <small>{tr(sources.length + " selected", "已选 " + sources.length + " 个来源")}</small>
          <button disabled={!sources.length || !question.trim()} aria-label={tr("Send", "发送")}>
            <ArrowUp size={18} />
          </button>
        </div>
      </form>
    </section>
  );
}
