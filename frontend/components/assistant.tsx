import { ChatOperation, useOps } from "./operations";
import { IdentityContext, MemorySuggestion, MemoryEvidence } from "./memory";
import { useContext } from "react";
import { ResearchPlan } from "./research-plan";
import type { Approval, Proposal } from "../lib/research";
import { ApprovalDialog } from "./approval-dialog";
import { useEffect, useState, useRef } from "react";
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
import { approvalState, type Session, type Scope } from "../lib/sessions";
import { scopeName } from "../lib/chat";
import { Mark } from "./art";
import { workspacePage } from "../lib/commands";
import { nav } from "./navigation";
import { SessionList } from "./session-list";
import { Sheet } from "./panels";
import { useText, useTime } from "./language";
import { receiptState } from "../lib/execution";

export function Assistant({
  resolveMemory,
  session,
  sessions,
  running,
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
  model,
  confirmPlan,
  decide,
  used,
}: {
  resolveMemory: (index: number, saved: boolean) => void;
  model?: string | null;
  confirmPlan: (p: Proposal, question: string) => void;
  decide: (index: number, approval: Approval, approve: boolean) => void;
  used: Set<string>;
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
  explore: (q: string) => void;
  signal: (q: string) => void;
  notes: Data["notes"];
  openNote: (id: string) => void;
}) {
  const tr = useText(),
    time = useTime(),
    { trades, items, offline } = useOps();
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
    bottom = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null);
  const workspace = !attached && (!session || session.scope.entry === "workspace");
  const busy = turns.some((t) => t.pending) || (workspace && model === undefined);
  const from = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const source = notes.find((n) => n.id === from);
  const identity = useContext(IdentityContext);
  const remembered = notes.filter((n) => n.memory);
  const idea =
    session?.scope.entry === "notebook" && source ? (session.scope.excerpt ?? source.text) : undefined;
  const [context, show] = useState(false);
  // A paused run opens its dialog once; closing it leaves a button on the turn.
  const [review, setReview] = useState<number>(),
    shown = useRef(new Set<string>());
  const last = turns.length - 1,
    waiting = turns[last]?.approval;
  function statusOf(approval: Approval, index: number) {
    const { tool, tools = tool ? [tool] : [] } = turns[index];
    const revision = tools.find((link) => link.id === approval.id)?.revision;
    return approvalState(approval, offline ? [] : [...trades, ...items], revision);
  }
  const ready = waiting && statusOf(waiting, last) === "ready";
  useEffect(() => {
    if (!waiting || !ready || shown.current.has(waiting.run)) return;
    shown.current.add(waiting.run);
    setReview(last);
  }, [waiting, last, ready]);
  const reviewing = review === undefined ? undefined : turns[review]?.approval;
  function close() {
    setMode(undefined);
    search("");
  }
  function start(id?: string) {
    close();
    show(false);
    if (narrow()) expand(false);
    choose(id);
    input.current?.focus();
  }
  useEffect(() => {
    if (turns.length) bottom.current?.scrollIntoView({ block: "nearest" });
  }, [session?.id, turns.length, busy, taskUpdate]);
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
        {session && reviewing && review !== undefined && statusOf(reviewing, review) === "ready" && (
          <ApprovalDialog
            approval={reviewing}
            busy={busy}
            close={() => setReview(undefined)}
            decide={(approve) => {
              setReview(undefined);
              decide(review, reviewing, approve);
            }}
          />
        )}
        <div className="chat-scroll">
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
              {idea && idea.length > 1500 && (
                <small>
                  {tr(
                    "Select a shorter passage in Notebook to create a draft.",
                    "请回到笔记选择较短的片段再创建草稿。",
                  )}
                </small>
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
                    pending,
                    model: originModel,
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
                        <p>{bold(answer)}</p>
                        {session.scope.entry === "workspace" && <PageLink text={question} go={go} />}
                        <details>
                          <summary>
                            <Check size={14} />
                            {tr("View context", "查看依据")}
                            {!!records?.length && " · " + records.length + tr(records.length === 1 ? " record" : " records", " 条记录")}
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
                        {suggestion && identity.enabled && (
                          <MemorySuggestion
                            key={suggestion.id}
                            draft={suggestion}
                            resolve={(saved) => resolveMemory(i, saved)}
                          />
                        )}
                        {error && !decision && i === turns.length - 1 && (
                          <button className="subtle" disabled={busy} onClick={() => send(question)}>
                            {tr("Retry", "重试")}
                          </button>
                        )}
                        {tools.map((link) => (
                          <ChatOperation
                            key={link.id}
                            link={link}
                            inDialog={link.id === approval?.id}
                          />
                        ))}
                        {approval && (
                          <ReviewAction
                            state={statusOf(approval, i)}
                            busy={busy}
                            open={() => setReview(i)}
                          />
                        )}
                        {proposal && (
                          <ResearchPlan
                            proposal={proposal}
                            confirm={
                              used.has(proposal.id) || busy
                                ? undefined
                                : () => confirmPlan(proposal, question)
                            }
                          />
                        )}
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
                            <button
                              disabled={!!idea && idea.length > 1500}
                              onClick={() =>
                                identity.enabled && workspace && model
                                  ? send(
                                      tr(
                                        "Create a signal for this idea. Ask me for missing details. ",
                                        "将这个想法设为信号，缺少条件请追问。",
                                      ) + (idea ?? question),
                                    )
                                  : signal(idea ?? question)
                              }
                            >
                              <Radio />
                              {tr("Create signal")}
                            </button>
                            {!proposal && (
                              <button
                                disabled={!!idea && idea.length > 1500}
                                onClick={() =>
                                  originModel || (model && workspace)
                                    ? send(tr("Backtest this idea: ", "请回测这个想法：") + question)
                                    : explore(idea ?? question)
                                }
                              >
                                <FlaskConical />
                                {tr("Start experiment")}
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </article>
                ),
              )}
              {linked}
              <div ref={bottom} />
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
              if (!text || busy) return;
              send(
                text,
                attached ? { entry: "notebook", note: attached.id, excerpt: attached.text } : undefined,
              );
              type("");
              if (!session) attach(undefined);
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
                    ? model
                      ? identity.enabled
                        ? tr("Actions require review", "操作需确认")
                        : tr("Research only", "仅研究")
                      : tr("Local actions", "本地操作")
                    : tr("Read only", "只读")}
                </small>
              )}
              {identity.enabled && workspace && (
                <button className="memory-control" type="button" onClick={() => go("settings/memory")}>
                  <Bookmark size={14} />
                  {tr("Memory", "记忆")}
                </button>
              )}
              {!identity.enabled &&
                !attached &&
                (!session || session.scope.entry === "workspace") &&
                !!remembered.length && (
                  <button className="memory-control" type="button" onClick={() => show(!context)}>
                    <Bookmark size={14} />
                    {tr("Preferences", "偏好")} · {remembered.length}
                  </button>
                )}
              <small className="chat-model">
                {workspace && model
                  ? model
                  : workspace && model === undefined
                    ? "…"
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
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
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

function ReviewAction({
  state,
  busy,
  open,
}: {
  state: ReturnType<typeof approvalState>;
  busy: boolean;
  open: () => void;
}) {
  const tr = useText();
  if (state === "ready")
    return (
      <button className="primary" disabled={busy} onClick={open}>
        {tr("Review request", "核对请求")}
      </button>
    );
  const labels = {
    approved: tr("Approved in review", "已在弹窗中批准"),
    declined: tr("Declined in review", "已在弹窗中拒绝"),
    closed: tr("This request is no longer pending.", "该审批已失效或已处理。"),
    unavailable: tr("Cannot verify this request yet.", "暂时无法核实此请求。"),
  };
  return <small className="approval-state">{labels[state]}</small>;
}
