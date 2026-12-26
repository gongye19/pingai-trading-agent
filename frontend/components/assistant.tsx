import { useEffect, useState, useRef } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  Bookmark,
  BookOpen,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  History,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  SquarePen,
  Trash2,
  X,
  FlaskConical,
  Radio,
} from "lucide-react";
import type { Data, Note } from "../lib/demo";
import type { Session, Scope } from "../lib/sessions";
import { scopeName } from "../lib/chat";
import { Mark } from "./art";
import { workspacePage } from "../lib/commands";
import { nav } from "./navigation";
import { Sheet } from "./panels";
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
  openNote,
  go,
  linked,
  taskUpdate,
}: {
  go: (path: string) => void;
  taskUpdate?: string;
  linked?: import("react").ReactNode;
  session?: Session;
  sessions: Session[];
  choose: (id?: string) => void;
  edit: (title?: string) => void;
  send: (q: string, scope?: Scope) => void;
  note: (q: string) => void;
  explore: (q: string) => void;
  signal: (q: string) => void;
  notes: Data["notes"];
  openNote: (id: string) => void;
}) {
  const tr = useText();
  const [mode, setMode] = useState<"history" | "rename" | "delete" | "notes">();
  const [filter, search] = useState(""),
    [draft, type] = useState(""),
    [attached, attach] = useState<Note>();
  const turns = session?.turns ?? [],
    bottom = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null);
  const from = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const source = notes.find((n) => n.id === from);
  const remembered = notes.filter((n) => n.memory);
  const idea =
    session?.scope.entry === "notebook" && source ? (session.scope.excerpt ?? source.text) : undefined;
  const [context, show] = useState(false);
  function close() {
    setMode(undefined);
    search("");
  }
  function start(id?: string) {
    close();
    choose(id);
    type("");
    attach(undefined);
    input.current?.focus();
  }
  useEffect(() => {
    if (turns.length) bottom.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, taskUpdate]);
  const prompts = [
    [
      ChartNoAxesCombined,
      tr("Portfolio review", "复盘组合"),
      tr("How is my portfolio doing?", "我的组合盈亏如何？"),
    ],
    [
      Radio,
      tr("Track a topic", "跟踪话题"),
      tr(
        "Every morning, summarize trending topics about NVDA on X.",
        "每天早上整理 X 上关于 NVDA 的热点，有新话题时提醒我。",
      ),
    ],
    [
      FlaskConical,
      tr("Test an idea", "验证想法"),
      tr("Buy $100 of GOOGL when it drops 3%", "谷歌下跌 3% 时买入 100 美元"),
    ],
  ] as const;
  const matches = (text: string) => text.toLowerCase().includes(filter.trim().toLowerCase());
  function conversations(list: Session[]) {
    return list.map((s) => (
      <button
        className="chat-row"
        key={s.id}
        onClick={() => start(s.id)}
        aria-current={session?.id === s.id ? "true" : undefined}
      >
        <MessageSquare size={16} />
        <span>{s.title}</span>
        <small>{scopeName(s.scope, tr)}</small>
        <ArrowUpRight size={14} />
      </button>
    ));
  }
  return (
    <section className={"chat-room " + (session ? "in-thread" : "new-chat")}>
      <div className="chat-tools">
        {session && (
          <>
            <b>{session.title}</b>
            <button
              className="icon-btn"
              aria-label={tr("Rename session", "重命名会话")}
              onClick={() => setMode("rename")}
            >
              <Pencil />
            </button>
            <button
              className="icon-btn"
              aria-label={tr("Delete session", "删除会话")}
              onClick={() => setMode("delete")}
            >
              <Trash2 />
            </button>
          </>
        )}
        <div className="chat-control">
          <button onClick={() => setMode("history")}>
            <History />
            {tr("History", "历史会话")}
          </button>
          <button onClick={() => start()}>
            <SquarePen />
            {tr("New chat", "新对话")}
          </button>
        </div>
      </div>
      {mode && (
        <Sheet
          center
          title={
            mode === "notes"
              ? tr("Choose a note", "选择笔记")
              : mode === "history"
                ? tr("History", "历史会话")
                : mode === "rename"
                  ? tr("Rename session", "重命名会话")
                  : tr("Delete session", "删除会话")
          }
          close={close}
        >
          <div className="sheet-body">
            {mode === "notes" || mode === "history" ? (
              <>
                <label className="chat-search">
                  <Search size={17} />
                  <input
                    autoFocus
                    aria-label={tr("Search", "搜索")}
                    placeholder={tr("Search", "搜索")}
                    value={filter}
                    onChange={(e) => search(e.target.value)}
                  />
                </label>
                <div className="chat-options">
                  {mode === "notes"
                    ? notes
                        .filter((n) => n.text.trim() && matches((n.title ?? "") + " " + n.text))
                        .map((n) => (
                          <button
                            key={n.id}
                            className="chat-row"
                            onClick={() => {
                              attach(n);
                              close();
                              input.current?.focus();
                            }}
                          >
                            <BookOpen size={16} />
                            <span>{n.title || n.text}</span>
                          </button>
                        ))
                    : conversations(
                        sessions.filter((s) =>
                          matches(s.title + " " + s.turns.map((t) => t.question).join(" ")),
                        ),
                      )}
                </div>
                <p className="no-chats">{tr("Nothing here yet", "暂无记录")}</p>
              </>
            ) : (
              <form
                className="edit-session line"
                onSubmit={(e) => {
                  e.preventDefault();
                  const title = String(new FormData(e.currentTarget).get("title") ?? "").trim();
                  if (mode === "rename" && !title) return;
                  edit(mode === "rename" ? title : undefined);
                  close();
                }}
              >
                {mode === "rename" ? (
                  <input
                    name="title"
                    aria-label={tr("Session name", "会话名称")}
                    autoFocus
                    required
                    maxLength={80}
                    defaultValue={session?.title}
                  />
                ) : (
                  <span>
                    {tr("Delete this conversation and all its messages?", "删除此会话及所有消息？")}
                  </span>
                )}
                <button className="primary">
                  {mode === "rename" ? tr("Save", "保存") : tr("Delete")}
                </button>
              </form>
            )}
          </div>
        </Sheet>
      )}
      <div className="chat-scroll">
        {!session ? (
          <div className="chat-welcome">
            <Mark size={38} />
            <h1>{tr("What are you researching?", "今天想研究什么？")}</h1>
          </div>
        ) : (
          <div className="thread-content">
            {source && (
              <button className="source-link" onClick={() => openNote(source.id)}>
                <BookOpen size={15} />
                {source.title || source.text.slice(0, 50)}
                <ArrowUpRight size={14} />
              </button>
            )}
            {idea && idea.length > 1500 && (
              <small>
                {tr(
                  "Select a shorter passage in Notebook to create a draft.",
                  "请回到笔记选择较短的片段再创建草稿。",
                )}
              </small>
            )}
            {turns.map(({ question, answer, evidence }, i) => (
              <article key={i}>
                <div className="question">{question}</div>
                <div className="reply">
                  <Mark size={25} />
                  <div>
                    <p>{answer}</p>
                    {session.scope.entry === "workspace" && <PageLink text={question} go={go} />}
                    <details>
                      <summary>
                        <Check size={14} />
                        {tr("View context", "查看依据")}
                        <ChevronDown size={14} />
                      </summary>
                      <small>{evidence}</small>
                    </details>
                    {i === turns.length - 1 && (
                      <div className="chat-actions">
                        <button
                          disabled={notes.some((n) => n.text === question)}
                          onClick={() => note(question)}
                        >
                          <Bookmark />
                          {notes.some((n) => n.text === question)
                            ? tr("Saved to notebook")
                            : tr("Save note")}
                        </button>
                        <button
                          disabled={!!idea && idea.length > 1500}
                          onClick={() => signal(idea ?? question)}
                        >
                          <Radio />
                          {tr("Create signal")}
                        </button>
                        <button
                          disabled={!!idea && idea.length > 1500}
                          onClick={() => explore(idea ?? question)}
                        >
                          <FlaskConical />
                          {tr("Start experiment")}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </article>
            ))}
            {linked}
            <div ref={bottom} />
          </div>
        )}
      </div>
      <div className="write-area">
        {context && (
          <div className="memory-peek">
            <div className="line">
              <b>{tr("Saved preferences", "已确认的偏好")}</b>
              <button className="icon-btn" onClick={() => show(false)} aria-label={tr("Close")}>
                <X />
              </button>
            </div>
            {remembered.map((n) => (
              <button className="chat-row" key={n.id} onClick={() => openNote(n.id)}>
                <Bookmark size={14} />
                <span>{n.memory}</span>
              </button>
            ))}
          </div>
        )}
        <form
          className="chat-box"
          onSubmit={(e) => {
            e.preventDefault();
            const text = draft.trim();
            if (!text) return;
            send(
              text,
              attached ? { entry: "notebook", note: attached.id, excerpt: attached.text } : undefined,
            );
            type("");
            attach(undefined);
            show(false);
          }}
        >
          {attached && (
            <button className="attached" type="button" onClick={() => attach(undefined)}>
              <BookOpen size={14} />
              <span>{attached.title || attached.text}</span>
              <X size={14} />
            </button>
          )}
          <textarea
            ref={input}
            value={draft}
            maxLength={1500}
            aria-label={tr("Ask PingAI")}
            placeholder={
              session
                ? tr("Ask a follow-up…", "继续追问…")
                : tr("Ask about the markets or describe an idea…", "询问行情，或写下一个投资想法…")
            }
            rows={2}
            onChange={(e) => type(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <div className="chat-foot">
            {!session && (
              <button type="button" className="attach-note" onClick={() => setMode("notes")}>
                <Plus size={16} />
                {tr("Add note", "引用笔记")}
              </button>
            )}
            {session && (
              <small>
                {scopeName(session.scope, tr)} ·{" "}
                {session.scope.entry === "workspace"
                  ? tr("Local actions", "本地操作")
                  : tr("Read only", "只读")}
              </small>
            )}
            {!attached && (!session || session.scope.entry === "workspace") && !!remembered.length && (
              <button className="memory-control" type="button" onClick={() => show(!context)}>
                <Bookmark size={14} />
                {tr("Preferences", "偏好")} · {remembered.length}
              </button>
            )}
            <small className="chat-model">{tr("Local demo", "本地演示")}</small>
            <button className="chat-send" disabled={!draft.trim()} aria-label={tr("Send idea")}>
              <ArrowUp size={19} />
            </button>
          </div>
        </form>
        {!session && (
          <>
            <div className="prompt-list">
              {prompts.map(([Icon, label, value]) => (
                <button
                  key={label}
                  onClick={() => {
                    type(value);
                    input.current?.focus();
                  }}
                >
                  <Icon />
                  {label}
                </button>
              ))}
            </div>
            {!!sessions.length && (
              <div className="recent-chats">
                <div className="line">
                  <small>{tr("Recent chats", "最近对话")}</small>
                  <button onClick={() => setMode("history")}>{tr("View all", "查看全部")}</button>
                </div>
                {conversations(sessions.slice(0, 3))}
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function PageLink({ text, go }: { text: string; go: (path: string) => void }) {
  const tr = useText(),
    path = workspacePage(text);
  if (!path) return null;
  return (
    <button className="secondary" onClick={() => go(path)}>
      {tr(nav.find(([key]) => key === path)?.[1] ?? "Experiments")}
      <ArrowUpRight size={15} />
    </button>
  );
}
