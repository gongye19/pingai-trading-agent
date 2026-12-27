import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Ellipsis,
  LoaderCircle,
  Pencil,
  Pin,
  PinOff,
  Search,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
import { sessionGroups, type ChatSummary } from "../../lib/chat/sessions";
import { useText } from "../shared/language";
import { Sheet } from "../workspace/panels";

type Props<T extends ChatSummary> = {
  notebook?: boolean;
  sessions: T[];
  active?: string;
  running?: Set<string>;
  replying?: (s: T) => boolean;
  deleteLocked?: (s: T) => boolean;
  choose: (id?: string) => void;
  edit: (target: T, patch?: { title: string } | { pinned: boolean }) => void;
};
export function SessionList<T extends ChatSummary>({
  sessions,
  active,
  running,
  replying,
  deleteLocked,
  choose,
  edit,
  notebook,
}: Props<T>) {
  const tr = useText();
  const [query, search] = useState(""),
    [searching, toggleSearch] = useState(false);
  const [menu, showMenu] = useState<{ id: string; above: boolean }>();
  const [editing, setEditing] = useState<{ target: T; action: "rename" | "delete" }>();
  const { pinned, recent } = sessionGroups(sessions, query);
  const current = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const reveal = useRef<string | null>(null);
  useLayoutEffect(() => {
    const el = list.current;
    if (!el || !reveal.current) return;
    const row = Array.from(el.querySelectorAll<HTMLElement>(".session-item")).find(
      (node) => node.dataset.session === reveal.current,
    );
    reveal.current = null;
    if (!row) return;
    row.querySelector<HTMLButtonElement>(".session-more")?.focus({ preventScroll: true });
    if (row.dataset.pinned === "true") el.scrollTop = 0;
    else row.scrollIntoView({ block: "nearest" });
  }, [sessions]);
  useEffect(() => {
    if (!menu) return;
    function outside(e: Event) {
      if (!current.current?.contains(e.target as Node)) showMenu(undefined);
    }
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") {
        current.current?.querySelector<HTMLButtonElement>(".session-more")?.focus();
        showMenu(undefined);
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [menu]);
  function reset() {
    search("");
    toggleSearch(false);
    showMenu(undefined);
  }
  function group(label: string, items: T[]) {
    if (!items.length) return null;
    return (
      <section className="session-group">
        <h3>{label}</h3>
        {items.map((s) => {
          const expanded = menu?.id === s.id;
          return (
            <div
              key={s.id}
              className="session-item"
              ref={expanded ? current : undefined}
              data-active={active === s.id}
              data-session={s.id}
              data-pinned={!!s.pinned}
            >
              <button
                type="button"
                className="session-select"
                aria-current={active === s.id ? "true" : undefined}
                title={s.title}
                onClick={() => {
                  reset();
                  choose(s.id);
                }}
              >
                <span>{s.title}</span>
                {(replying?.(s) || running?.has(s.id)) && (
                  <LoaderCircle
                    size={15}
                    role="img"
                    aria-label={
                      replying?.(s)
                        ? tr("Reply in progress", "正在回复")
                        : tr("Calculating experiment", "实验计算中")
                    }
                  />
                )}
              </button>
              <button
                className="session-more"
                type="button"
                aria-label={tr("Options for ", "会话选项 ") + s.title}
                aria-expanded={expanded}
                onClick={(e) =>
                  showMenu(
                    expanded
                      ? undefined
                      : {
                          id: s.id,
                          above:
                            e.currentTarget.getBoundingClientRect().bottom >
                            window.innerHeight - 155,
                        },
                  )
                }
              >
                <Ellipsis size={16} />
              </button>
              {expanded && (
                <div className={"session-pop" + (menu.above ? " above" : "")}>
                  <button
                    onClick={() => {
                      showMenu(undefined);
                      if (!notebook) reveal.current = s.id;
                      edit(s, { pinned: !s.pinned });
                    }}
                  >
                    {s.pinned ? <PinOff /> : <Pin />}
                    {s.pinned
                      ? tr("Unpin", "取消置顶")
                      : notebook
                        ? tr("Pin", "置顶")
                        : tr("Pin to top", "置顶会话")}
                  </button>
                  <button
                    onClick={() => {
                      showMenu(undefined);
                      setEditing({ target: s, action: "rename" });
                    }}
                  >
                    <Pencil />
                    {tr("Rename", "重命名")}
                  </button>
                  <button
                    disabled={deleteLocked?.(s)}
                    onClick={() => {
                      showMenu(undefined);
                      if (notebook) setEditing({ target: s, action: "delete" });
                      else edit(s);
                    }}
                  >
                    <Trash2 />
                    {tr("Delete", "删除")}
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </section>
    );
  }
  return (
    <aside className="session-list" id="chat-sessions" aria-label={tr("Sessions", "会话")}>
      {!notebook && <SessionResize />}
      <div className="line session-heading">
        <h2>{tr("Sessions", "会话")}</h2>
        <button
          type="button"
          className="icon-btn"
          aria-expanded={searching}
          aria-label={tr("Search conversations", "搜索会话")}
          onClick={() => (searching ? reset() : toggleSearch(true))}
        >
          {searching ? <X /> : <Search />}
        </button>
      </div>
      {searching && (
        <input
          autoFocus
          className="session-search"
          type="search"
          value={query}
          aria-label={tr("Search chats", "查找对话")}
          placeholder={tr("Search chats…", "搜索标题和消息…")}
          onChange={(e) => search(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") reset();
          }}
        />
      )}
      <button
        aria-label={tr("New chat", "新对话")}
        data-new-chat={!notebook || undefined}
        className="session-new"
        type="button"
        onClick={() => {
          reset();
          choose();
        }}
      >
        <SquarePen size={17} />
        <span>{tr("New chat", "新对话")}</span>
      </button>
      <div className="session-scroll" ref={list}>
        {group(tr("Pinned", "置顶"), pinned)}
        {group(tr("Recent", "最近会话"), recent)}
        {!pinned.length && !recent.length && (
          <p>
            {query.trim()
              ? tr("No matching conversations", "没有匹配的会话")
              : tr("Your chats will appear here.", "开始对话后，会话会显示在这里。")}
          </p>
        )}
      </div>
      {editing && (
        <Sheet
          center
          title={
            editing.action === "rename"
              ? tr("Rename session", "重命名会话")
              : tr("Delete session", "删除会话")
          }
          close={() => setEditing(undefined)}
        >
          <form
            className="sheet-body stack"
            onSubmit={(e) => {
              e.preventDefault();
              const title = String(new FormData(e.currentTarget).get("title") ?? "").trim();
              if (editing.action === "rename" && !title) return;
              edit(editing.target, editing.action === "rename" ? { title } : undefined);
              setEditing(undefined);
            }}
          >
            {editing.action === "rename" ? (
              <input
                name="title"
                autoFocus
                required
                maxLength={80}
                aria-label={tr("Session name", "会话名称")}
                defaultValue={editing.target.title}
              />
            ) : (
              <p>
                {tr(
                  "Delete this conversation? Notes and sources will stay in your notebook.",
                  "删除这条会话？笔记和来源会保留。",
                )}
                <br />
                <b>{editing.target.title}</b>
              </p>
            )}
            <div className="actions">
              <button type="button" className="secondary" onClick={() => setEditing(undefined)}>
                {tr("Cancel")}
              </button>
              <button className="primary">
                {editing.action === "rename" ? tr("Save", "保存") : tr("Delete", "删除")}
              </button>
            </div>
          </form>
        </Sheet>
      )}
    </aside>
  );
}

function SessionResize() {
  const tr = useText();
  const bar = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(170);
  const [max, setMax] = useState(460);
  useEffect(() => {
    const grid = bar.current?.closest<HTMLElement>(".chat-layout");
    if (!grid) return;
    try {
      const saved = Number(localStorage.getItem("pingai-session-width"));
      if (saved >= 90 && saved <= 460) setWidth(saved);
    } catch {
      /* Storage may be disabled. */
    }
    const observer = new ResizeObserver(([entry]) =>
      setMax(Math.max(90, Math.min(460, Math.floor(entry.contentRect.width * 0.44)))),
    );
    observer.observe(grid);
    return () => observer.disconnect();
  }, []);
  const value = Math.min(max, width);
  useEffect(() => {
    bar.current
      ?.closest<HTMLElement>(".chat-layout")
      ?.style.setProperty("--sessions", value + "px");
  }, [value]);
  function resize(size: number) {
    const next = Math.max(90, Math.min(max, Math.round(size)));
    setWidth(next);
    try {
      localStorage.setItem("pingai-session-width", String(next));
    } catch {
      /* Session only. */
    }
  }
  return (
    <div
      ref={bar}
      className="session-resize"
      tabIndex={0}
      role="separator"
      aria-orientation="vertical"
      aria-label={tr("Resize sessions", "调整会话栏宽度")}
      aria-valuenow={value}
      aria-valuemin={90}
      aria-valuemax={max}
      onPointerDown={(e) => {
        if (e.button === 0) e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          resize(e.clientX - e.currentTarget.parentElement!.getBoundingClientRect().left);
      }}
      onDoubleClick={() => resize(170)}
      onKeyDown={(e) => {
        const next: Record<string, number> = {
          Home: 90,
          End: max,
          ArrowLeft: value - 16,
          ArrowRight: value + 16,
        };
        if (Object.hasOwn(next, e.key)) {
          e.preventDefault();
          resize(next[e.key]);
        }
      }}
    />
  );
}
