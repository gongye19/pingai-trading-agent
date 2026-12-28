import {
  reviewAnswer,
  visibleQuestion,
  repeatedReview,
  resentQuestion,
  visibleRecords,
} from "../../lib/chat/review-display";
import { NotebookBadge } from "../knowledge/notebook-badge";
import { AccessLink } from "../accounts/wallet-access";
import { TaskReceipt, TaskStatus } from "./background-tasks";
import type { Trial } from "../../lib/local/studio";
import { ChatOperation, useOps } from "../operations/operations";
import { IdentityContext, MemoryEvidence } from "../knowledge/memory";
import { useContext, useLayoutEffect, useState, useRef, useSyncExternalStore } from "react";
import { RecordCard } from "./record-card";
import { research, ApiError, type Approval } from "../../lib/api/research";
import { ApprovalCard } from "./approval-dialog";
import { ArrowUpRight, Bookmark, BookOpen, PanelLeft, SquarePen } from "lucide-react";
import type { Data } from "../../lib/local/demo";
import {
  approvalState,
  backgroundTasks,
  preview,
  type BackgroundTask,
  type Session,
  type Turn,
} from "../../lib/chat/sessions";
import { alertPrompt } from "../../lib/chat/alert-form";
import { AlertEditor } from "./alert-form";
import { ResearchSources } from "../shared/research-sources";
import { Wordmark } from "../shared/art";
import { Answer, Steps } from "./answer";
import { workspacePage } from "../../lib/chat/commands";
import { nav } from "../workspace/navigation";
import { SessionList } from "./session-list";
import { ChatComposer, type DraftTemplate } from "./chat-composer";
import { useText, useTime } from "../shared/language";
import { receiptState } from "../../lib/accounts/execution";
import { MemoryReceipt } from "./memory-receipt";
import "./inline.css";

export function Assistant({
  drafts,
  template,
  session,
  sessions,
  running,
  choose,
  edit,
  send,
  stop,
  note,
  notes,
  openNote,
  go,
  linked,
  trials,
  stopRun,
  openServer,
  model,
  decide,
}: {
  drafts: Map<string, string>;
  template?: DraftTemplate;
  model?: string | null;
  decide: (index: number, approval: Approval, approve: boolean) => void;
  go: (path: string) => void;
  trials: Trial[];
  stopRun: (t: Trial) => void;
  openServer: (kind: string, id: string) => void;
  linked?: import("react").ReactNode;
  session?: Session;
  sessions: Session[];
  running: Set<string>;
  choose: (id?: string) => void;
  edit: (target: Session, patch?: { title: string } | { pinned: boolean }) => void;
  send: (q: string, priorQuestions?: string[]) => boolean;
  stop: (turn: Turn) => void;
  note: (q: string) => void;
  notes: Data["notes"];
  openNote: (id: string) => void;
}) {
  const tr = useText(),
    time = useTime(),
    { trades, items, offline, researchOnly } = useOps();
  // On a narrow workspace the session list replaces the thread instead of squeezing it.
  const narrow = () => !window.matchMedia("(min-width: 776px)").matches;
  const [expanded, expand] = useState(() => !narrow());
  const turns = session?.turns ?? [],
    scroll = useRef<HTMLDivElement>(null),
    follow = useRef(true),
    sent = useRef(false),
    lastTop = useRef(0),
    input = useRef<HTMLTextAreaElement>(null);
  const workspace = !session || session.scope.entry === "workspace";
  const tasks = backgroundTasks(session?.id, items, trials);
  function openTask(task: BackgroundTask) {
    if (task.kind === "trial") go("experiment/" + task.id);
    else openServer("idea", task.id);
  }
  function runningCard(kind: BackgroundTask["kind"], id: string) {
    const task = tasks.find((t) => t.kind === kind && t.id === id);
    if (!task) return null;
    return (
      <RecordCard
        key={kind + id}
        kind={kind === "trial" ? "backtest" : "idea"}
        state="active"
        status={tr("Running", "运行中")}
        title={task.title || (kind === "idea" ? tr("Idea", "想法") : tr("Backtest", "回测"))}
        open={() => openTask(task)}
      >
        {task.days ? task.days + " " + tr("days", "天") : null}
      </RecordCard>
    );
  }
  const empty = workspace && turns.length === 0;
  const activeReply = turns.find((t) => t.pending);
  const canGuide = activeReply && !activeReply.decision && !activeReply.stopping;
  const busy = !!activeReply || (workspace && model === undefined);
  const from = session?.scope.entry === "notebook" ? session.scope.note : undefined;
  const source = notes.find((n) => n.id === from);
  const identity = useContext(IdentityContext);
  function evidence(records: NonNullable<Turn["records"]>) {
    const visible = visibleRecords(records, items, researchOnly);
    if (!visible.length) return null;
    return (
      <ul className="record-evidence">
        {visible.map((record, index) => (
          <li key={record.id + "-" + index}>
            <time dateTime={record.at}>{time(record.at)}</time>
            {record.title} · {receiptState(record.state, tr)}
          </li>
        ))}
      </ul>
    );
  }
  function statusOf(approval: Approval, index: number) {
    const { tool, tools = tool ? [tool] : [] } = turns[index];
    const revision = tools.find((link) => link.id === approval.id)?.revision;
    return approvalState(approval, offline ? [] : [...trades, ...items], revision);
  }
  function start(id?: string) {
    if (narrow()) expand(false);
    choose(id);
    input.current?.focus();
  }
  function ask(question: string, priorQuestions?: string[]) {
    if (!send(question, priorQuestions)) return false;
    sent.current = true;
    return true;
  }
  function followEnd() {
    const el = scroll.current;
    if (!el || !follow.current) return;
    el.scrollTop = el.scrollHeight;
    lastTop.current = el.scrollTop;
  }
  // Reset after the new turn mounts, never for a delta or a background result.
  useLayoutEffect(() => {
    const el = scroll.current;
    if (!el || !session || empty || !el.firstElementChild) return;
    follow.current = true;
    followEnd();
    const observer = new ResizeObserver(followEnd);
    observer.observe(el.firstElementChild);
    observer.observe(el);
    return () => observer.disconnect();
  }, [session?.id, empty]);
  useLayoutEffect(() => {
    if (sent.current) {
      sent.current = false;
      follow.current = true;
    }
    followEnd();
  }, [turns.length, busy]);
  return (
    <div className={"chat-layout" + (expanded ? "" : " sessions-hidden")}>
      {expanded && (
        <SessionList
          sessions={sessions}
          active={session?.id}
          running={running}
          replying={(s) => s.turns.some((t) => !!t.pending)}
          deleteLocked={(s) => s.turns.some((t) => !!t.pending && !!t.decision)}
          choose={start}
          edit={edit}
        />
      )}
      <section className={"chat-room " + (empty ? "new-chat" : "in-thread")}>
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
        </div>
        <div
          className="chat-scroll"
          ref={scroll}
          onWheel={(e) => {
            if (e.deltaY < 0) follow.current = false;
          }}
          onClickCapture={(e) => {
            // Expanding history is reading, not a request to follow the live tail.
            if (e.target instanceof Element && e.target.closest(".answer-steps summary"))
              follow.current = false;
          }}
          onScroll={(e) => {
            const el = e.currentTarget;
            // A growing answer changes the gap without the reader scrolling up.
            if (el.scrollHeight - el.scrollTop - el.clientHeight <= 1) follow.current = true;
            else if (el.scrollTop < lastTop.current) follow.current = false;
            lastTop.current = el.scrollTop;
          }}
        >
          {!session || empty ? (
            <div className="chat-welcome" role="img" aria-label="PingAI">
              <Wordmark width={156} />
            </div>
          ) : (
            <div className="thread-content" key={session.id}>
              {source && (
                <button className="source-link" onClick={() => openNote(source.id)}>
                  <BookOpen size={15} />
                  {source.title || source.text.slice(0, 50)}
                  <NotebookBadge />
                  <ArrowUpRight size={14} />
                </button>
              )}
              {turns.map(
                (
                  {
                    question,
                    answer,
                    steps,
                    durationMs,
                    proposal,
                    tool,
                    tools = tool ? [tool] : [],
                    error,
                    retryable,
                    pending,
                    [preview]: live,
                    alertForm,
                    memorySaved,
                    suggestion,
                    records,
                    recall,
                    approval,
                    decision,
                  },
                  i,
                ) =>
                  resentQuestion(turns, i) ? null : turns[i].interrupted && !answer ? (
                    <article key={i}>
                      <div className="question">{question}</div>
                    </article>
                  ) : turns[i].ideaResult || turns[i].trialResult ? (
                    <TaskReceipt
                      key={i}
                      turn={turns[i]}
                      sessionId={session.id}
                      trials={trials}
                      go={go}
                    />
                  ) : (
                    <article key={i} data-pending={!!pending}>
                      {visibleQuestion(turns[i]) && <div className="question">{question}</div>}
                      <div className="reply">
                        <div>
                          {pending && live ? (
                            <PendingAnswer live={live} />
                          ) : (
                            <>
                              {(!decision || !!steps?.length) && (
                                <Steps steps={steps} durationMs={durationMs} />
                              )}
                              {error ? (
                                <p role="alert">{tr(answer)}</p>
                              ) : (
                                <Answer
                                  text={
                                    alertForm &&
                                    i === turns.length - 1 &&
                                    workspace &&
                                    !approval &&
                                    !researchOnly &&
                                    !offline &&
                                    !!model
                                      ? alertPrompt(alertForm, answer, tr)
                                      : reviewAnswer(turns[i])
                                  }
                                />
                              )}
                              {!approval && turns[i].access && <AccessLink need={turns[i].access!} />}
                            </>
                          )}
                          {!pending &&
                            !error &&
                            !decision &&
                            !approval &&
                            !tools.length &&
                            !proposal &&
                            session.scope.entry === "workspace" && (
                              <PageLink text={question} go={go} />
                            )}
                          {!pending && (
                            <>
                              <ResearchSources sources={turns[i].sources} />
                              {records && evidence(records)}
                              {!!recall?.length && <MemoryEvidence refs={recall} />}
                            </>
                          )}
                          {alertForm &&
                            !researchOnly &&
                            workspace &&
                            !approval &&
                            !pending &&
                            !error &&
                            !turns.slice(i + 1).some((t) => !t.ideaResult && !t.trialResult) && (
                              <AlertEditor form={alertForm} answer={answer} disabled={busy || !model} send={ask} />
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
                              i === turns.length - 1 && (turns[i].workspaceLost ? (
                                <Reconnect key={session.id + i} question={question}
                                  disabled={busy || !model}
                                  retry={() => ask(question, turns[i].priorQuestions)} />
                              ) : (
                                <button
                                  className="subtle"
                                  disabled={busy || !model}
                                  onClick={() => ask(question, turns[i].priorQuestions)}
                                >
                                  {tr("Retry", "重试")}
                                </button>
                              ))
                            ) : (
                              <button className="subtle" onClick={() => go("notifications")}>
                                {tr("View notifications", "查看通知")} <ArrowUpRight size={15} />
                              </button>
                            ))}
                          {tools.map((link) => {
                            if (
                              researchOnly &&
                              (link.kind === "trade" || link.kind === "strategy" || link.tracking)
                            )
                              return null;
                            if (repeatedReview(turns, i, link)) return null;
                            if (link.kind === "idea") return runningCard("idea", link.id);
                            if (approval?.id === link.id && statusOf(approval, i) === "ready")
                              return null;
                            // Older drafts must not expose manual start or direct trade buttons here.
                            if (items.some((item) => item.id === link.id && item.state === "draft"))
                              return null;
                            return (
                              <ChatOperation key={link.id} link={link} openServer={openServer} />
                            );
                          })}
                          {approval && !researchOnly && (
                            <ReviewAction
                              state={statusOf(approval, i)}
                              approval={approval}
                              busy={busy}
                              decide={(approve) => decide(i, approval, approve)}
                            />
                          )}
                          {proposal &&
                            !turns.some((t) => t.trialResult === proposal.id) &&
                            runningCard("trial", proposal.id)}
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
                                <NotebookBadge />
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
        <ChatComposer
          drafts={drafts}
          template={template}
          ref={input}
          background={
            workspace && <TaskStatus tasks={tasks} open={openTask} stop={stopRun} />
          }
          notes={notes}
          sessionId={session?.id}
          showExamples={empty}
          researchOnly={researchOnly}
          offline={workspace && model === null}
          busy={busy && !canGuide}
          stop={canGuide ? () => stop(activeReply) : undefined}
          send={ask}
        />
      </section>
    </div>
  );
}

// Probe the original workspace with its X-Workspace-Id. Calling /identity
// here could silently create a different guest. Never replay the POST.
function Reconnect({ question, disabled, retry }: {
  question: string;
  disabled: boolean;
  retry: () => void;
}) {
  const tr = useText();
  const [state, setState] = useState<"idle" | "checking" | "ready" | "lost" | "offline">("idle");
  const [copied, setCopied] = useState<boolean>();
  async function check() {
    setState("checking");
    try {
      await research("sessions");
      setState("ready");
    } catch (e) {
      setState(e instanceof ApiError && [401, 409].includes(e.status) ? "lost" : "offline");
    }
  }
  return (
    <div className="chat-reconnect" role="status">
      {state === "lost" && <p>{tr(
        "Copy your question before reloading. You may need to sign in again.",
        "请先复制问题再重新加载，可能需要重新登录。"
      )}</p>}
      {state === "offline" && <p>{tr("Cannot reach the server yet.", "暂时无法连接服务器。")}</p>}
      {state === "ready" ? (
        <button className="subtle" disabled={disabled} onClick={retry}>
          {tr("Reconnected · Resend question", "已重新连接 · 重新发送问题")}
        </button>
      ) : (
        <button className="subtle" disabled={state === "checking"} onClick={check}>
          {state === "checking" ? tr("Checking…", "正在检查…") : tr("Reconnect", "重新连接")}
        </button>
      )}
      <button className="subtle" onClick={async () => {
        try {
          await navigator.clipboard.writeText(question);
          setCopied(true);
        } catch { setCopied(false); }
      }}>{copied ? tr("Copied", "已复制") : tr("Copy question", "复制问题")}</button>
      {copied === false && <p>{tr("Select the question above to copy it.", "请选中上方问题手动复制。")}</p>}
      {state === "lost" && <button className="subtle" onClick={() => location.reload()}>
        {tr("Reload workspace", "重新加载工作区")}
      </button>}
    </div>
  );
}

function PageLink({ text, go }: { text: string; go: (path: string) => void }) {
  const tr = useText(),
    path = workspacePage(text);
  const { researchOnly } = useOps();
  if (!path || (researchOnly && (path === "accounts" || path === "tracking"))) return null;
  return (
    <button className="secondary" onClick={() => go(path)}>
      {path === "notifications"
        ? tr("Notifications", "通知")
        : path === "ideas"
          ? tr("Ideas")
          : tr(nav.find(([key]) => key === path)?.[1] ?? "Experiments")}
      {path === "notebook" && <NotebookBadge />}
      <ArrowUpRight size={15} />
    </button>
  );
}

function PendingAnswer({ live }: { live: NonNullable<Turn[typeof preview]> }) {
  const steps = useSyncExternalStore(live.subscribe, live.steps, live.steps);
  const text = useSyncExternalStore(live.subscribe, live.read, live.read);
  return (
    <div className="pending-answer" aria-busy="true">
      <Steps steps={steps} live={live} />
      {text && <Answer text={text} />}
    </div>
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
  const ops = useOps();
  if (state === "unavailable" && (ops.offline || ops.loading || !ops.enabled)) return (
    <small className="approval-state" role="status">
      {ops.loading ? tr("Checking request…", "正在核对请求…") : tr("Cannot verify this request while offline.", "离线时无法核实此请求。")}{" "}
      {ops.enabled && ops.offline && <button className="subtle" onClick={() => void ops.refresh()}>{tr("Retry", "重试")}</button>}
    </small>
  );
  if (state === "ready") return <ApprovalCard approval={approval} busy={busy} decide={decide} />;
  const labels = {
    approved: tr("Approved", "已批准"),
    declined: tr("Declined", "已拒绝"),
    closed: tr("This request is no longer pending.", "该审批已失效或已处理。"),
    unavailable: tr("Cannot verify this request yet.", "暂时无法核实此请求。"),
  };
  return <small className="approval-state">{labels[state]}</small>;
}
