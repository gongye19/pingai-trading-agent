import { useState, useEffect, useRef } from "react";
import {
  Bold,
  Italic,
  Heading2,
  List,
  Code,
  ArrowUpRight,
  Bookmark,
  Check,
  ChevronRight,
  File,
  FileText,
  FlaskConical,
  Link2,
  MessageSquare,
  Paperclip,
  Plus,
  Radio,
  Search,
  SquarePen,
  Trash2,
  Upload,
  X,
  ChartNoAxesCombined,
  Quote,
  BookOpen,
  ExternalLink,
} from "lucide-react";
import { type Note, now, id, mentionedAssets } from "../lib/demo";
import { type Studio, trialTitle } from "../lib/studio";
import { SessionList } from "./session-list";
import {
  askNotebook,
  type NotebookChats,
  attachment,
  heading,
  references,
  webLink,
} from "../lib/notebook";
import { useText } from "./language";
import { Sheet } from "./panels";
import { ImportSource } from "./import-source";
import { NotebookChat } from "./notebook-chat";
import { Mark } from "./art";

type Props = {
  data: Studio;
  changeChats: (chats: NotebookChats) => void;
  selected?: string;
  go: (path: string) => void;
  newNote: () => void;

  remove: (note: Note) => void;
  save: (note: Note, label?: string) => void;
  handoff: (action: "signal" | "experiment" | "chat", text: string, note: Note) => void;
};
export function Notebook({ data, changeChats, selected, go, newNote, remove, save, handoff }: Props) {
  const tr = useText();
  const [q, search] = useState(""),
    [panel, show] = useState<"add" | "link" | "memory">();
  const [file, setFile] = useState<File>();
  const [query, filter] = useState("");
  const [selection, select] = useState("");
  const [preview, view] = useState("");
  const n = data.notes.find((x) => x.id === selected)!;
  const [history, showHistory] = useState(false);
  const chats = data.notebookChats ?? { items: [] };
  const current = chats.items.find((item) => item.id === chats.active);
  const [omitted, omit] = useState<string[]>([]);
  const excluded = current
    ? data.notes.filter((note) => !current.sourceIds.includes(note.id)).map((note) => note.id)
    : omitted;
  function exclude(ids: string[]) {
    if (!current) return omit(ids);
    const sourceIds = data.notes.filter((note) => !ids.includes(note.id)).map((note) => note.id);
    changeChats({
      ...chats,
      items: chats.items.map((item) => (item === current ? { ...item, sourceIds } : item)),
    });
  }
  const chosen = data.notes.filter((x) => !excluded.includes(x.id));
  function create(text = "") {
    const item = { id: id(), text, date: now() };
    save(item, tr("Note created", "已新建笔记"));
    open(item);
  }
  const editor = useRef<HTMLTextAreaElement>(null);
  function format(prefix: string, suffix = "") {
    const field = editor.current;
    if (!field || !n) return;
    const { selectionStart: a, selectionEnd: b } = field;
    const text = n.text.slice(0, a) + prefix + n.text.slice(a, b) + suffix + n.text.slice(b);
    if (text.length > 50000) return;
    update({ text });
    requestAnimationFrame(() => {
      field.focus();
      field.setSelectionRange(a + prefix.length, b + prefix.length);
    });
  }
  const dirty = useRef(false);

  const [drag, dragging] = useState(false);
  const [saved, savedAt] = useState(false);
  useEffect(() => {
    search("");
    show(undefined);
    setFile(undefined);
  }, [selected]);
  const [failed, fail] = useState(false);
  useEffect(() => {
    select("");
    savedAt(false);
    fail(false);
    dirty.current = false;
    view("");
    if (!n?.file) return;
    let active = true,
      url = "";
    attachment(n.id)
      .then((blob) => {
        if (!active) return;
        if (blob) {
          url = URL.createObjectURL(blob);
          view(url);
        } else fail(true);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [n?.id, n?.file]);
  const filtered = data.notes.filter((x) =>
    [x.text, x.title, x.url, x.excerpt, x.memory, x.file?.name]
      .join(" ")
      .toLowerCase()
      .includes(q.trim().toLowerCase()),
  );
  const notes = filtered.filter((x) => !x.kind),
    sources = filtered.filter((x) => x.kind);
  const refs = n && references(n, data);
  const subject = selection.trim() || n?.text.trim() || "";
  const symbols = mentionedAssets(subject);
  const tags = Array.from(new Set(subject.match(/#[\p{L}\d_-]+/gu) ?? []));
  const points = subject
    .split(/[\n。！？!?]+/)
    .map((x) => x.trim())
    .filter(Boolean);
  const question = subject.match(/[^\n。！？!?]+[?？]/)?.[0];
  function close() {
    show(undefined);
    setFile(undefined);
    filter("");
  }
  function add(f?: File) {
    setFile(f);
    show("add");
  }
  function open(x: Note) {
    close();
    search("");
    go("notebook/" + x.id);
  }
  function update(patch: Partial<Note>) {
    dirty.current = true;
    savedAt(false);
    save({ ...n, ...patch, date: now() });
  }
  function commit() {
    if (dirty.current) {
      save(n, tr("Note updated", "笔记已更新"));
      dirty.current = false;
      savedAt(true);
    }
  }
  function list(items: Note[]) {
    return items.map((x) => {
      const Icon =
        x.kind === "link" ? Link2 : x.kind === "file" ? File : x.kind === "clip" ? Quote : FileText;
      return (
        <div className="source-row" key={x.id}>
          <button
            className="book-item"
            aria-current={x === n ? "page" : undefined}
            onClick={() => open(x)}
          >
            <Icon />
            <span>
              <b>{heading(x) || tr("Untitled", "未命名")}</b>
              <small>{tr(x.date)}</small>
            </span>
            {x.memory && <Bookmark size={13} />}
          </button>
          <input
            type="checkbox"
            aria-label={tr("Include ", "引用 ") + heading(x)}
            checked={!excluded.includes(x.id)}
            onChange={() =>
              exclude(excluded.includes(x.id) ? excluded.filter((k) => k !== x.id) : [...excluded, x.id])
            }
          />
        </div>
      );
    });
  }
  return (
    <div
      className={"notebook-grid" + (n ? " writing" : "") + (drag ? " dropping" : "")}
      onDragOver={(e) => {
        if (!panel && e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          dragging(true);
        }
      }}
      onDragLeave={(e) => {
        if (!(e.relatedTarget instanceof Node) || !e.currentTarget.contains(e.relatedTarget))
          dragging(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        dragging(false);
        if (!panel && e.dataTransfer.files[0]) add(e.dataTransfer.files[0]);
      }}
      onPaste={(e) => {
        if (!panel && e.clipboardData.files[0]) {
          e.preventDefault();
          add(e.clipboardData.files[0]);
        }
      }}
    >
      <div className="book-rail">
        <div className="book-switch" role="group" aria-label={tr("Notebook views", "笔记本视图")}>
          <button aria-pressed={!history} onClick={() => showHistory(false)}>
            <BookOpen size={15} />
            {tr("Sources", "来源")}
          </button>
          <button aria-pressed={history} onClick={() => showHistory(true)}>
            <MessageSquare size={15} />
            {tr("Sessions", "会话")}
          </button>
        </div>
        {history ? (
          <SessionList
            notebook
            sessions={chats.items.map((item) => ({
              ...item,
              turns: item.turns.map((t) => ({
                question: t.question,
                answer: t.quotes.map((q) => q.text).join(" "),
              })),
            }))}
            active={current?.id}
            choose={(active) => {
              changeChats({ ...chats, active });
              if (!active) showHistory(false);
            }}
            edit={(target, patch) =>
              changeChats({
                active: !patch && current?.id === target.id ? undefined : chats.active,
                items: patch
                  ? chats.items.map((c) => (c.id === target.id ? { ...c, ...patch } : c))
                  : chats.items.filter((c) => c.id !== target.id),
              })
            }
          />
        ) : (
          <div className="library">
            <div className="book-heading">
              <h2>{tr("Library", "资料库")}</h2>
              <label className="entity">
                {tr("All", "全选")}
                <input
                  type="checkbox"
                  checked={!!chosen.length && chosen.length === data.notes.length}
                  onChange={(e) => exclude(e.target.checked ? [] : data.notes.map((x) => x.id))}
                />
              </label>
            </div>
            <div className="book-buttons">
              <button className="add-source" onClick={() => add()}>
                <Plus />
                {tr("Source", "来源")}
              </button>
              <button className="add-source" data-new-note onClick={newNote}>
                <SquarePen />
                {tr("Note", "笔记")}
              </button>
            </div>
            <label className="chat-search">
              <Search size={16} />
              <input
                value={q}
                onChange={(e) => search(e.target.value)}
                aria-label={tr("Search notebook", "搜索笔记和资料")}
                placeholder={tr("Search notebook", "搜索笔记和资料")}
              />
            </label>
            <div className="group-name">
              {tr("Notes", "观点笔记")}
              <small>{notes.length}</small>
            </div>
            {list(notes)}
            {!notes.length && (
              <button className="subtle" onClick={newNote}>
                <Plus />
                {tr("New note")}
              </button>
            )}
            <div className="group-name">
              {tr("Sources", "参考资料")}
              <small>{sources.length}</small>
            </div>
            {list(sources)}
            {!sources.length && (
              <button className="file-hint" onClick={() => add()}>
                <Upload size={18} />
                {q
                  ? tr("No matching sources", "没有匹配的资料")
                  : tr("Drop a file, save a link or paste text", "拖入文件、保存链接或粘贴文本")}
              </button>
            )}
          </div>
        )}
      </div>
      <NotebookChat
        sources={chosen}
        notes={data.notes}
        chat={current}
        showSources={() => showHistory(false)}
        send={(question) => {
          changeChats(askNotebook(chats, chosen, question, id()));
          omit([]);
          showHistory(true);
        }}
        open={open}
        add={() => add()}
        write={create}
      />
      {n ? (
        <aside className="book-writing">
          <div className="note-page" key={n.id}>
            <div className="line note-tools">
              <small>
                <BookOpen size={15} />
                {n.kind ? tr("Source", "参考资料") : tr("Note", "观点笔记")}
                <ChevronRight size={13} />
                {tr(n.date)}
              </small>
              <div className="entity">
                {saved && (
                  <small>
                    <Check size={13} />
                    {tr("Saved locally", "已在本地保存")}
                  </small>
                )}
                <button
                  className="icon-btn"
                  aria-label={tr("Close editor", "收起编辑器")}
                  onClick={() => go("notebook")}
                >
                  <X />
                </button>
                <button className="icon-btn" aria-label={tr("Delete note")} onClick={() => remove(n)}>
                  <Trash2 />
                </button>
              </div>
            </div>
            <input
              className="note-title"
              aria-label={tr("Title", "标题")}
              placeholder={tr("Untitled", "未命名")}
              value={n.title ?? ""}
              maxLength={100}
              onChange={(e) => update({ title: e.target.value })}
              onBlur={commit}
            />
            {n.url && webLink(n.url) && (
              <a className="file-link" href={n.url} target="_blank" rel="noreferrer">
                <ExternalLink size={15} />
                {n.url}
              </a>
            )}
            {n.file && (
              <>
                {preview && (
                  <a className="file-link" download={n.file.name} href={preview}>
                    <Paperclip size={15} />
                    {n.file.name} · {Math.ceil(n.file.size / 1024)} KB
                  </a>
                )}
                {failed && (
                  <small role="alert">
                    {tr("File unavailable in this browser.", "当前浏览器中找不到附件。")}
                  </small>
                )}
                {preview && /^image\/(png|jpeg|webp|gif|avif)$/.test(n.file.type) && (
                  <img alt={n.file.name} className="file-preview" src={preview} />
                )}
              </>
            )}
            {n.excerpt && (
              <details open className="raw-source">
                <summary>
                  {tr("Source text", "原文")}
                  {n.file && n.file.size > 32000 ? " · " + tr("First 32 KB", "前 32 KB") : ""}
                </summary>
                <p>{n.excerpt}</p>
                <button
                  className="subtle"
                  onClick={() => {
                    select(n.excerpt!.slice(0, 1500));
                  }}
                >
                  {tr("Use excerpt", "使用摘录")}
                  {n.excerpt.length > 1500 ? tr(" · first 1,500 characters", " · 前 1500 字") : ""}
                </button>
              </details>
            )}
            {n.kind && <div className="group-name">{tr("My thoughts", "我的观点")}</div>}
            <div className="book-format">
              {(
                [
                  [Heading2, "## ", "", tr("Heading", "标题")],
                  [Bold, "**", "**", tr("Bold", "加粗")],
                  [Italic, "*", "*", tr("Italic", "斜体")],
                  [List, "- ", "", tr("List", "列表")],
                  [Code, "`", "`", tr("Code", "行内代码")],
                ] as const
              ).map(([Icon, before, after, label]) => (
                <button
                  className="icon-btn"
                  key={label}
                  type="button"
                  title={label}
                  aria-label={label}
                  onClick={() => format(before, after)}
                >
                  <Icon />
                </button>
              ))}
              <button
                className="icon-btn"
                onClick={() => show("link")}
                title={tr("Link", "关联")}
                aria-label={tr("Link", "关联")}
              >
                <Link2 />
              </button>
              <small>Markdown</small>
            </div>
            <textarea
              ref={editor}
              className="note-text"
              data-saved-editor
              aria-label={tr("Note text")}
              value={n.text}
              onChange={(e) => {
                select("");
                update({ text: e.target.value });
              }}
              onSelect={(e) =>
                select(n.text.slice(e.currentTarget.selectionStart, e.currentTarget.selectionEnd))
              }
              onBlur={commit}
              maxLength={50000}
              placeholder={tr(
                "Write your own view here. Link another note with [[title]].",
                "写下你的判断、理由或反例，用 [[标题]] 关联其他笔记。",
              )}
            />
            <div className="note-foot">
              <small>
                {n.text.length} {tr("characters", "字")}
              </small>
              <button onClick={() => show("link")}>
                <Link2 size={15} />
                {tr("Link a note or source", "关联笔记或资料")}
              </button>
            </div>
          </div>
          <details className="insights">
            <summary>{tr("Insights & connections", "整理与关联")}</summary>
            <div className="book-heading">
              <h2>
                <Mark size={20} />
                {tr("Insights", "整理与关联")}
              </h2>
              <small>{tr("Local", "本地整理")}</small>
            </div>
            <div className="reading">
              <div className="group-name">
                {selection.trim() ? tr("Selected text", "已选文字") : tr("Key idea", "观点摘录")}
                {selection.trim() && (
                  <button aria-label={tr("Clear selection", "取消选取")} onClick={() => select("")}>
                    <X size={14} />
                  </button>
                )}
              </div>
              <p>
                {points[0]?.split(/\.\s/)[0].slice(0, 180) ||
                  tr(
                    "Write your view to start. Source text is kept separate.",
                    "写下你的观点后再整理，资料原文会单独保留。",
                  )}
              </p>
              {(symbols.length > 0 || tags.length > 0) && (
                <div className="topics">
                  {[...symbols, ...tags].slice(0, 7).map((t) => (
                    <span key={t}>{t}</span>
                  ))}
                </div>
              )}
              {!!subject && (
                <>
                  <div className="group-name">{tr("Worth testing", "待验证")}</div>
                  <p>
                    {question && points.length > 1 && !question.includes(points[0])
                      ? question.slice(0, 150)
                      : /drop|fall|跌|回撤/i.test(subject)
                        ? tr(
                            "Which reference price and holding period should we compare?",
                            "用哪个价格作为跌幅基准？持有多久后比较？",
                          )
                        : tr(
                            "What would change your view? Choose an observable event and a time window.",
                            "什么情况会改变你的判断？先明确可观察的事件和时间范围。",
                          )}
                  </p>
                </>
              )}
            </div>
            <div className="note-actions">
              {(
                [
                  ["chat", MessageSquare, tr("Discuss in AI Workspace", "在 AI 工作区讨论")],
                  ["signal", Radio, tr("Create signal", "创建信号")],
                  ["experiment", FlaskConical, tr("Test as a strategy", "发起策略实验")],
                ] as const
              ).map(([action, Icon, label]) => (
                <button
                  key={action}
                  data-handoff={action}
                  disabled={!subject || subject.length > 1500}
                  onClick={() => handoff(action, subject, n)}
                >
                  <Icon />
                  {label}
                  <ArrowUpRight />
                </button>
              ))}
              {subject.length > 1500 && (
                <small>
                  {tr(
                    "Select up to 1,500 characters to continue.",
                    "请在正文中选择不超过 1500 字的片段。",
                  )}
                </small>
              )}
            </div>
            <div className="relation-head">
              <b>{tr("Connections", "关联")}</b>
              <button
                className="icon-btn"
                aria-label={tr("Link a note or source", "关联笔记或资料")}
                onClick={() => show("link")}
              >
                <Plus />
              </button>
            </div>
            {refs.outgoing.map((x) => (
              <button className="ref-item" key={x.id} onClick={() => open(x)}>
                <Link2 />
                <span>{heading(x)}</span>
              </button>
            ))}
            {refs.incoming.map((x) => (
              <button className="ref-item" key={x.id} onClick={() => open(x)}>
                <ArrowUpRight />
                <span>{heading(x)}</span>
                <small>{tr("Backlink", "反向链接")}</small>
              </button>
            ))}
            {refs.jobs.map((j) => (
              <button className="ref-item" key={j.id} onClick={() => go("job/" + j.id)}>
                <Radio />
                <span>{j.title}</span>
              </button>
            ))}
            {refs.trials.map((t) => (
              <button className="ref-item" key={t.id} onClick={() => go("experiment/" + t.id)}>
                <FlaskConical />
                <span>{trialTitle(t)}</span>
              </button>
            ))}
            {refs.papers.map((s) => (
              <button className="ref-item" key={s.id} onClick={() => go("strategy/" + s.id)}>
                <ChartNoAxesCombined />
                <span>{s.name}</span>
              </button>
            ))}
            {refs.chats.map((s) => (
              <button className="ref-item" key={s.id} onClick={() => go("chat/" + s.id)}>
                <MessageSquare />
                <span>{s.title}</span>
              </button>
            ))}
            {!Object.values(refs).some((a) => a.length) && (
              <button className="empty-ref" onClick={() => show("link")}>
                {tr("Link related research or another idea", "关联支持或反驳这条观点的资料")}
              </button>
            )}
            <div className="memory-block">
              <button onClick={() => show("memory")}>
                <Bookmark size={16} fill={n.memory ? "currentColor" : "none"} />
                {n.memory
                  ? tr("Saved preference", "已确认的偏好")
                  : tr("Save as preference", "记为个人偏好")}
                <ChevronRight size={15} />
              </button>
              {n.memory && <p>{n.memory}</p>}
            </div>
          </details>
        </aside>
      ) : selected ? (
        <p className="empty">{tr("Note unavailable", "找不到这条笔记")}</p>
      ) : null}
      {panel === "add" && (
        <ImportSource
          initial={file}
          cancel={close}
          added={(item) => {
            save(item, tr("Source added", "资料已添加"));
            open(item);
          }}
        />
      )}
      {panel === "link" && n && (
        <Sheet center title={tr("Link a note or source", "关联笔记或资料")} close={close}>
          <div className="sheet-body stack">
            <input
              placeholder={tr("Search notebook", "搜索笔记和资料")}
              aria-label={tr("Search notebook", "搜索笔记和资料")}
              value={query}
              onChange={(e) => filter(e.target.value)}
            />
            <div className="chat-options">
              {data.notes
                .filter((x) => x !== n && heading(x).toLowerCase().includes(query.toLowerCase()))
                .map((x) => {
                  const active = n.links?.includes(x.id);
                  return (
                    <button
                      className="chat-row"
                      key={x.id}
                      aria-pressed={!!active}
                      onClick={() => {
                        save(
                          {
                            ...n,
                            links: active
                              ? n.links?.filter((i) => i !== x.id)
                              : [...(n.links ?? []), x.id],
                          },
                          tr("Links updated", "关联已更新"),
                        );
                        close();
                      }}
                    >
                      <FileText size={15} />
                      <span>{heading(x) || tr("Untitled", "未命名")}</span>
                      {active ? <X size={15} /> : <Plus size={15} />}
                    </button>
                  );
                })}
            </div>
            <p className="no-chats">
              {tr("No other matching notes or sources.", "没有其他匹配的笔记或资料。")}
            </p>
          </div>
        </Sheet>
      )}
      {panel === "memory" && n && (
        <Sheet center title={tr("Personal preference", "个人偏好")} close={close}>
          <form
            className="sheet-body stack"
            onSubmit={(e) => {
              e.preventDefault();
              const memory = String(new FormData(e.currentTarget).get("memory")).trim();
              if (memory) {
                save({ ...n, memory }, tr("Preference confirmed", "偏好已确认"));
                close();
              }
            }}
          >
            <p>
              {tr(
                "Only this statement will be available to general chats. It cannot change trading rules. Edit or remove it here.",
                "仅将以下文字用于 AI 工作区的普通对话，不会修改交易规则。可在这里修改或撤回。",
              )}
            </p>
            <textarea
              name="memory"
              required
              rows={4}
              maxLength={300}
              defaultValue={n.memory ?? subject.slice(0, 300)}
              aria-label={tr("Personal preference", "个人偏好")}
            />
            <div className="actions">
              {n.memory && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    save({ ...n, memory: undefined }, tr("Preference removed", "偏好已撤回"));
                    close();
                  }}
                >
                  {tr("Forget", "撤回")}
                </button>
              )}
              <button className="primary">{tr("Confirm preference", "确认偏好")}</button>
            </div>
          </form>
        </Sheet>
      )}
    </div>
  );
}
