import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Bookmark,
  Check,
  ChevronDown,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import type { Data } from "../lib/demo";
import type { Session } from "../lib/sessions";
import { scopeName } from "../lib/chat";
import { Mark } from "./art";
import { Composer } from "./overview";
import { useText } from "./language";

export function Assistant({
  session,
  sessions,
  choose,
  edit,
  send,
  note,
  explore,
  signal,
  notes,
}: {
  session?: Session;
  sessions: Session[];
  choose: (id?: string) => void;
  edit: (title?: string) => void;
  send: (q: string) => void;
  note: (q: string) => void;
  explore: (q: string) => void;
  signal: (q: string) => void;
  notes: Data["notes"];
}) {
  const tr = useText();
  const [newDraft, resetDraft] = useState(0);
  const [mode, setMode] = useState<"rename" | "delete">();
  const turns = session?.turns ?? [];
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (turns.length) bottom.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length]);
  const prompts = [
    tr("How is my portfolio doing?", "我的组合盈亏如何？"),
    tr("Why didn’t NVDA buy again?", "为什么 NVDA 没有再次买入？"),
    tr("Buy $100 of GOOGL when it drops 3%", "谷歌下跌 3% 时买入 100 美元"),
  ];
  return (
    <section className="assistant">
      <div className="session-bar line">
        <label>
          <select
            aria-label={tr("Sessions", "会话")}
            value={session?.id ?? ""}
            onChange={(e) => choose(e.target.value || undefined)}
          >
            <option value="">{tr("New session", "新建会话")}</option>
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <ChevronDown size={15} />
        </label>
        {session && (
          <>
            <button
              className="icon-btn"
              aria-label={tr("Rename session", "重命名会话")}
              onClick={() => setMode("rename")}
            >
              <Pencil size={15} />
            </button>
            <button
              className="icon-btn"
              aria-label={tr("Delete session", "删除会话")}
              onClick={() => setMode("delete")}
            >
              <Trash2 size={15} />
            </button>
          </>
        )}
        <button
          className="secondary"
          onClick={() => {
            choose();
            resetDraft((i) => i + 1);
          }}
        >
          <Plus />
          {tr("New session", "新建会话")}
        </button>
      </div>
      {mode && session && (
        <form
          className="line edit-session"
          onSubmit={(e) => {
            e.preventDefault();
            const title = String(new FormData(e.currentTarget).get("title") ?? "").trim();
            if (mode === "rename" && !title) return;
            edit(mode === "rename" ? title : undefined);
            setMode(undefined);
          }}
        >
          {mode === "rename" ? (
            <input
              name="title"
              aria-label={tr("Session name", "会话名称")}
              autoFocus
              required
              maxLength={80}
              defaultValue={session.title}
            />
          ) : (
            <span>{tr("Delete this conversation and all its messages?", "删除此会话及所有消息？")}</span>
          )}
          <button className="secondary">{mode === "rename" ? tr("Save", "保存") : tr("Delete")}</button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => setMode(undefined)}
            aria-label={tr("Cancel")}
          >
            <X />
          </button>
        </form>
      )}
      {!turns.length ? (
        <div className="welcome">
          <Mark size={48} />
          <h1>{tr("What’s your market idea?")}</h1>
          <p>{tr("Explore a thought or draft a rule for a simulated trade.")}</p>
        </div>
      ) : (
        <small className="scope-label">
          {scopeName(session!.scope, tr)} · {tr("Read-only chat", "只读对话")}
        </small>
      )}
      {turns.map(({ question, answer, evidence }, i) => (
        <article key={i}>
          <div className="question">{question}</div>
          <div className="reply">
            <Mark size={26} />
            <div>
              <b>PingAI</b>
              <p>{answer}</p>
              <details>
                <summary>
                  <Check size={14} />
                  {tr("View context", "查看依据")}
                  <ChevronDown size={14} />
                </summary>
                <small>{evidence}</small>
              </details>
              {i === turns.length - 1 && (
                <div className="actions start">
                  <button
                    className="secondary"
                    disabled={notes.some((n) => n.text === question)}
                    onClick={() => note(question)}
                  >
                    <Bookmark />
                    {notes.some((n) => n.text === question) ? tr("Saved to notebook") : tr("Save note")}
                  </button>
                  <button className="secondary" onClick={() => signal(question)}>
                    {tr("Create signal")}
                  </button>
                  <button className="primary" onClick={() => explore(question)}>
                    {tr("Start experiment")}
                    <ArrowRight />
                  </button>
                </div>
              )}
            </div>
          </div>
        </article>
      ))}
      <Composer
        key={newDraft}
        large
        ask={send}
        placeholder={
          turns.length
            ? tr("Ask a follow-up…", "继续追问…")
            : tr("Describe an idea or a research question…")
        }
      />
      <small className="disclosure">
        <Sparkles size={14} />
        {tr("Interactive demo · Local examples, no connected AI model or orders.")}
      </small>
      {!turns.length && (
        <div className="examples">
          {prompts.map((q) => (
            <button key={q} onClick={() => send(q)}>
              {q}
              <ArrowRight size={15} />
            </button>
          ))}
        </div>
      )}
      <div ref={bottom} />
    </section>
  );
}
