import { ChatOperation, useOps } from "./operations";
import { IdentityContext, MemoryEvidence } from "./memory";
import { useContext, useEffect, useState, useRef, useSyncExternalStore } from "react";
import { ResearchPlan } from "./research-plan";
import type { Approval } from "../lib/research";
import { ApprovalCard } from "./approval-dialog";
import {
  ArrowUp,
  ArrowUpRight,
  Bookmark,
  BookOpen,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  PanelLeft,
  Plus,
  Search,
  SquarePen,
  X,
  FlaskConical,
  Radio,
} from "lucide-react";
import type { Data, Note } from "../lib/demo";
import { approvalState, preview, type Session, type Scope, type Turn } from "../lib/sessions";
import { scopeName } from "../lib/chat";
import { Mark } from "./art";
import { workspacePage } from "../lib/commands";
import { nav } from "./navigation";
import { SessionList } from "./session-list";
import { Sheet } from "./panels";
import { useText, useTime } from "./language";
import { receiptState } from "../lib/execution";
import { MemoryReceipt } from "./memory-receipt";
import "./inline.css";

export function Assistant({
  session,
  sessions,
  running,
  choose,
  edit,
  send,
  note,
  notes,
  openNote,
  go,
  linked,
  taskUpdate,
  model,
  decide,
}: {
  model?: string | null;
  decide: (index: number, approval: Approval, approve: boolean) => void;
  go: (path: string) => void;
  taskUpdate?: string;
  linked?: import("react").ReactNode;
  session?: Session;
  sessions: Session[];
  running: Set<string>;
  choose: (id?: string) => void;
  edit: (target: Session, patch?: { title: string } | { pinned: boolean }) => void;
  send: (q: string, scope?: Scope) => void;
  note: (q: string) => void;
  notes: Data["notes"];
  openNote: (id: string) => void;
}) {
  const tr = useText(),
    time = useTime(),
    { trades, items, offline, refresh } = useOps();
  // On a narrow workspace the session list replaces the thread instead of squeezing it.
  const narrow = () => !window.matchMedia("(min-width: 776px)").matches;
  const [mode, setMode] = useState<"notes">(),
    [expanded, expand] = useState(() => !narrow());
  const [filter, search] = useState(""),
    [drafts, setDrafts] = useState<Record<string, string>>({}),
    [reference, attach] = useState<Note>();
  const draftKey = session?.id ?? "new";
  const draft = drafts[draftKey] ?? "";
  const type = (value: string) => setDrafts((old) => ({ ...old, [draftKey]: value }));
  const attached = session ? undefined : reference;
  const turns = session?.turns ?? [],
    scroll = useRef<HTMLDivElement>(null),
    follow = useRef(true),
    input = useRef<HTMLTextAreaElement>(null);
  const workspace = !attached && (!session || session.scope.entry === "workspace");
  const busy = turns.some((t) => t.pending) || (workspace && model === undefined);
  const from = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const source = notes.find((n) => n.id === from);
  const identity = useContext(IdentityContext);
  function statusOf(approval: Approval, index: number) {
    const { tool, tools = tool ? [tool] : [] } = turns[index];
    const revision = tools.find((link) => link.id === approval.id)?.revision;
    return approvalState(approval, offline ? [] : [...trades, ...items], revision);
  }
  function close() {
    setMode(undefined);
    search("");
  }
  function start(id?: string) {
    close();
    if (narrow()) expand(false);
    choose(id);
    input.current?.focus();
  }
  // Stay at the latest line during streaming unless the reader has scrolled up.
  useEffect(() => {
    const el = scroll.current;
    if (!el || !session || !el.firstElementChild) return;
    follow.current = true;
    const observer = new ResizeObserver(() => {
      if (follow.current) el.scrollTop = el.scrollHeight;
    });
    observer.observe(el.firstElementChild);
    return () => observer.disconnect();
  }, [session?.id]);
  useEffect(() => {
    const el = scroll.current;
    if (el && turns.length && follow.current) el.scrollTop = el.scrollHeight;
  }, [turns.length, busy, taskUpdate]);
  const prompts = [
    [
      ChartNoAxesCombined,
      tr("Portfolio review", "复盘组合"),
      tr("How is my portfolio doing?", "我的组合盈亏如何？"),
    ],
    [
      Radio,
      tr("Track a topic", "跟踪话题"),
      tr("Summarize NVDA trends on X every morning.", "每天早上整理 X 上关于 NVDA 的热点。"),
    ],
    [
      FlaskConical,
      tr("Test an idea", "验证想法"),
      tr("Buy $100 of GOOGL when it drops 3%", "谷歌下跌 3% 时买入 100 美元"),
    ],
  ] as const;
  const matches = (text: string) => text.toLowerCase().includes(filter.trim().toLowerCase());
  return (
    <div className={"chat-layout" + (expanded ? "" : " sessions-hidden")}>
      {expanded && (
        <SessionList
          sessions={sessions}
          active={session?.id}
          running={running}
          choose={start}
          edit={edit}
        />
      )}
      <section className={"chat-room " + (session ? "in-thread" : "new-chat")}>
        <div className="chat-tools">
          <button
            className="icon-btn"
            aria-label={
              expanded ? tr("Hide sessions", "收起会话列表") : tr("Show sessions", "展开会话列表")
            }
            aria-expanded={expanded}
            aria-controls="chat-sessions"
            onClick={() => expand(!expanded)}
          >
            <PanelLeft />
          </button>
          {!expanded && (
            <button
              data-new-chat
              className="icon-btn"
              aria-label={tr("New chat", "新对话")}
              onClick={() => start()}
            >
              <SquarePen />
            </button>
          )}
          <b title={session?.title}>{session?.title ?? (!expanded ? tr("AI Workspace") : "")}</b>
        </div>
        {mode === "notes" && (
          <Sheet center title={tr("Choose a note", "选择笔记")} close={close}>
            <div className="sheet-body">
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
                {notes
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
                  ))}
              </div>
              <p className="no-chats">{tr("Nothing here yet", "暂无记录")}</p>
            </div>
          </Sheet>
        )}
        <div
          className="chat-scroll"
          ref={scroll}
          onScroll={(e) => {
            const el = e.currentTarget;
            follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
          }}
        >
          {!session ? (
            <div className="chat-welcome">
              <Mark size={48} />
              <h1>{tr("What are you researching?", "今天想研究什么？")}</h1>
            </div>
          ) : (
            <div className="thread-content" key={session.id}>
              {source && (
                <button className="source-link" onClick={() => openNote(source.id)}>
                  <BookOpen size={15} />
                  {source.title || source.text.slice(0, 50)}
                  <ArrowUpRight size={14} />
                </button>
              )}
              {turns.map(
                (
                  {
                    question,
                    answer,
                    evidence,
                    proposal,
                    tool,
                    tools = tool ? [tool] : [],
                    error,
                    retryable,
                    pending,
                    [preview]: live,
                    memorySaved,
                    suggestion,
                    records,
                    recall,
                    approval,
                    decision,
                  },
                  i,
                ) => (
                  <article key={i}>
                    <div className="question">{question}</div>
                    <div className="reply">
                      <Mark size={25} />
                      <div>
                        {pending && live ? (
                          <PendingAnswer live={live} fallback={answer} />
                        ) : (
                          <p role={error ? "alert" : undefined}>
                            {bold(error ? tr(answer) : answer)}
                          </p>
                        )}
                        {!pending && !error && !approval && session.scope.entry === "workspace" && (
                          <PageLink text={question} go={go} />
                        )}
                        {!pending && (
                          <details>
                            <summary>
                              <Check size={14} />
                              {tr("View context", "查看依据")}
                              {!!records?.length &&
                                " · " +
                                  records.length +
                                  tr(records.length === 1 ? " record" : " records", " 条记录")}
                              <ChevronDown size={14} />
                            </summary>
                            <small>{evidence}</small>
                            {!!records?.length && (
                              <ul className="record-evidence">
                                {records.map((record, index) => (
                                  <li key={record.id + "-" + index}>
                                    <time dateTime={record.at}>{time(record.at)}</time>
                                    {record.title} · {receiptState(record.state, tr)}
                                  </li>
                                ))}
                              </ul>
                            )}
                            {!!recall?.length && <MemoryEvidence refs={recall} />}
                          </details>
                        )}
                        {memorySaved && identity.enabled && (
                          <MemoryReceipt key={memorySaved.id} memory={memorySaved} />
                        )}
                        {suggestion && !memorySaved && (
                          <small>
                            {tr("Old suggestion · No memory saved", "历史建议 · 未保存为记忆")}
                          </small>
                        )}
                        {error &&
                          !pending &&
                          (retryable === true && !decision && !approval ? (
                            i === turns.length - 1 && (
                              <button
                                className="subtle"
                                disabled={busy || !model}
                                onClick={() => send(question)}
                              >
                                {tr("Retry", "重试")}
                              </button>
                            )
                          ) : (
                            <button
                              className="subtle"
                              onClick={() => {
                                go("activity");
                                void refresh();
                              }}
                            >
                              {tr("View activity", "查看活动记录")} <ArrowUpRight size={15} />
                            </button>
                          ))}
                        {tools.map((link) => {
                          if (approval?.id === link.id && statusOf(approval, i) === "ready")
                            return null;
                          // Older drafts must not expose manual start or direct trade buttons here.
                          if (items.some((item) => item.id === link.id && item.state === "draft"))
                            return null;
                          return <ChatOperation key={link.id} link={link} inDialog />;
                        })}
                        {approval && (
                          <ReviewAction
                            state={statusOf(approval, i)}
                            approval={approval}
                            busy={busy}
                            decide={(approve) => decide(i, approval, approve)}
                          />
                        )}
                        {proposal && <ResearchPlan proposal={proposal} />}
                        {i === turns.length - 1 && !pending && !error && !suggestion && (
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
                          </div>
                        )}
                      </div>
                    </div>
                  </article>
                ),
              )}
              {linked}
            </div>
          )}
        </div>
        <div className="write-area">
          {!session && !draft && !attached && (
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
                  <span>{value}</span>
                  <ArrowUpRight size={14} />
                </button>
              ))}
            </div>
          )}
          <form
            className="chat-box"
            onSubmit={(e) => {
              e.preventDefault();
              const text = draft.trim();
              if (!text || busy) return;
              follow.current = true;
              send(
                text,
                attached
                  ? { entry: "notebook", note: attached.id, excerpt: attached.text }
                  : undefined,
              );
              type("");
              if (!session) attach(undefined);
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
                  : tr(
                      "Ask about the markets or describe an idea…",
                      "询问行情，或写下一个投资想法…",
                    )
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
                    ? model
                      ? identity.enabled
                        ? tr("Orders require approval", "交易需审批")
                        : tr("Research only", "仅研究")
                      : tr("Read only", "只读")
                    : tr("Read only", "只读")}
                </small>
              )}
              <small className="chat-model">
                {workspace && model
                  ? model
                  : workspace && model === undefined
                    ? "…"
                    : workspace
                      ? tr("Agent offline", "Agent 离线")
                      : tr("Local demo", "本地演示")}
              </small>
              <button
                className="chat-send"
                disabled={!draft.trim() || busy}
                aria-label={tr("Send idea")}
              >
                <ArrowUp size={19} />
              </button>
            </div>
          </form>
        </div>
      </section>
    </div>
  );
}

// Model answers are plain text; only **bold** is rendered. React escapes the rest.
function bold(text: string) {
  return text
    .split(/\*\*(.+?)\*\*/g)
    .map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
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

function PendingAnswer({
  live,
  fallback,
}: {
  live: NonNullable<Turn[typeof preview]>;
  fallback: string;
}) {
  const text = useSyncExternalStore(live.subscribe, live.read, live.read);
  return (
    <p className="pending-answer" aria-busy="true">
      {bold(text || fallback)}
    </p>
  );
}

function ReviewAction({
  state,
  approval,
  busy,
  decide,
}: {
  state: ReturnType<typeof approvalState>;
  approval: Approval;
  busy: boolean;
  decide: (approve: boolean) => void;
}) {
  const tr = useText();
  if (state === "ready") return <ApprovalCard approval={approval} busy={busy} decide={decide} />;
  const labels = {
    approved: tr("Approved", "已批准"),
    declined: tr("Declined", "已拒绝"),
    closed: tr("This request is no longer pending.", "该审批已失效或已处理。"),
    unavailable: tr("Cannot verify this request yet.", "暂时无法核实此请求。"),
  };
  return <small className="approval-state">{labels[state]}</small>;
}
