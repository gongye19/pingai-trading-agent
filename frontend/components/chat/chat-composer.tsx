import { NotebookBadge } from "../knowledge/notebook-badge";
import { createPortal } from "react-dom";
import { useState, type RefObject } from "react";
import {
  ArrowUp,
  Square,
  ArrowUpRight,
  ChartNoAxesCombined,
  Dna,
  Activity,
  TrendingDown,
  BookOpen,
  Search,
} from "lucide-react";
import type { Note } from "../../lib/local/demo";
import { Sheet } from "../workspace/panels";
import { useText } from "../shared/language";

// The picker is a local UI preview. Only the text field can reach send().
function NotebookPicker({ notes }: { notes: Note[] }) {
  const tr = useText();
  const [selected, setSelected] = useState<string[]>([]);
  const [open, toggle] = useState(false);
  const [filter, search] = useState("");
  const title = (n: Note) =>
    n.title?.trim() ||
    n.file?.name ||
    n.url ||
    n.text.trim().slice(0, 90) ||
    n.excerpt?.slice(0, 90) ||
    tr("Untitled", "未命名");
  const kind = { clip: tr("Clip", "摘录"), file: tr("File", "文件"), link: tr("Link", "链接") };
  const matches = notes.filter((n) => title(n).toLowerCase().includes(filter.trim().toLowerCase()));
  const count = notes.filter((n) => selected.includes(n.id)).length;
  const close = () => {
    toggle(false);
    search("");
  };
  return (
    <>
      <button
        className="attach-note"
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => toggle(true)}
      >
        <BookOpen size={15} />
        {tr("Notebook", "知识库")}
        <NotebookBadge />
        {count > 0 && <b>{count}</b>}
      </button>
      {open &&
        createPortal(
          <Sheet
            center
            title={tr("Notebook · In development", "Notebook 知识库 · 开发中")}
            close={close}
          >
            <div className="sheet-body stack note-picker">
              <small>
                {tr(
                  "Selection is local to this view. Notes aren’t sent or searched by the assistant.",
                  "仅在当前界面选择，不会发送笔记内容或用于 AI 检索。",
                )}
              </small>
              <label className="chat-search">
                <Search size={16} />
                <input
                  value={filter}
                  autoFocus
                  onChange={(e) => search(e.target.value)}
                  aria-label={tr("Filter notes", "筛选笔记")}
                  placeholder={tr("Filter notes", "筛选笔记")}
                />
              </label>
              <div className="chat-options">
                {matches.map((n) => (
                  <label key={n.id} className="chat-row">
                    <input
                      type="checkbox"
                      checked={selected.includes(n.id)}
                      onChange={() =>
                        setSelected((ids) =>
                          ids.includes(n.id) ? ids.filter((id) => id !== n.id) : [...ids, n.id],
                        )
                      }
                    />
                    <span title={title(n)}>{title(n)}</span>
                    <small>{n.kind ? kind[n.kind] : tr("Note", "笔记")}</small>
                  </label>
                ))}
                {!matches.length && (
                  <p className="empty">
                    {notes.length
                      ? tr("No matches", "没有匹配的笔记")
                      : tr("No notes yet", "暂无笔记")}
                  </p>
                )}
              </div>
              <div className="actions">
                <button
                  type="button"
                  disabled={!count}
                  className="subtle"
                  onClick={() => setSelected([])}
                >
                  {tr("Clear selection", "清空选择")}
                </button>
                <button type="button" className="primary" onClick={close}>
                  {tr("Done", "完成")}
                </button>
              </div>
            </div>
          </Sheet>,
          document.body,
        )}
    </>
  );
}

export type DraftTemplate = { key: "experiment" | "guide" | `news-${string}`; text: string };

export function ChatComposer({
  drafts,
  template,
  sessionId,
  showExamples,
  researchOnly,
  background,
  notes,
  busy,
  stop,
  offline,
  send,
  ref,
}: {
  drafts: Map<string, string>;
  template?: DraftTemplate;
  sessionId?: string;
  showExamples: boolean;
  researchOnly: boolean;
  background?: React.ReactNode;
  notes: Note[];
  busy: boolean;
  offline: boolean;
  stop?: () => void;
  send: (text: string) => boolean;
  ref: RefObject<HTMLTextAreaElement | null>;
}) {
  const tr = useText();
  const draftKey = sessionId ? "session-" + sessionId : template?.key ?? "new";
  const [texts, setTexts] = useState(() => Object.fromEntries(drafts));
  const draft = texts[draftKey] ?? template?.text ?? "";
  function type(value: string) {
    if (value) drafts.set(draftKey, value);
    else drafts.delete(draftKey);
    setTexts((prev) => ({ ...prev, [draftKey]: value }));
  }
  const prompts = [
    [
      ChartNoAxesCombined,
      tr("I think Anthropic is overvalued.", "我觉得 Anthropic 的估值太高了。"),
    ],
    [Dna, tr("Biotech is going to be massive.", "生物科技未来大有可为。")],
    [Activity, tr("I’m nervous about the market this month.", "我有点担心这个月的市场走势。")],
    [
      TrendingDown,
      researchOnly
        ? tr("Notify me if ETH drops 3% today.", "如果 ETH 今天跌了 3%，请提醒我。")
        : tr(
            "If ETH drops 3% today, buy $100 of it.",
            "如果 ETH 今天跌了 3%，就买入 100 美元的 ETH。",
          ),
    ],
  ] as const;
  return (
    <div className="write-area">
      {background}
      {showExamples && (
        <div className="prompt-list">
          {prompts.map(([Icon, value]) => (
            <button
              key={value}
              type="button"
              disabled={draft.length > 0}
              onClick={() => {
                type(value);
                ref.current?.focus({ preventScroll: true });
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
          if (send(text)) type("");
        }}
      >
        <textarea
          ref={ref}
          value={draft}
          autoFocus={!!template}
          data-experiment-draft={template?.key === "experiment" || undefined}
          data-guide-draft={template?.key === "guide" || undefined}
          maxLength={1500}
          aria-label={tr("Ask PingAI")}
          placeholder={
            stop
              ? tr("Add guidance to this reply…", "补充说明，引导当前回复…")
              : sessionId
                ? tr("Ask a follow-up…", "继续追问…")
                : tr("Ask about the markets or describe an idea…", "询问行情，或写下一个投资想法…")
          }
          rows={2}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              if (!e.repeat) e.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <div className="chat-foot">
          <NotebookPicker key={draftKey} notes={notes} />
          {offline && <small>{tr("Agent offline", "Agent 离线")}</small>}
          {stop && (
            <button
              type="button"
              className="chat-stop"
              onClick={stop}
              aria-label={tr("Stop reply", "停止回复")}
              title={tr("Stop reply", "停止回复")}
            >
              <Square size={13} fill="currentColor" />
            </button>
          )}
          <button
            className="chat-send"
            disabled={!draft.trim() || busy}
            aria-label={stop ? tr("Send guidance", "发送补充") : tr("Send idea")}
            title={stop ? tr("Send guidance", "发送补充") : undefined}
          >
            <ArrowUp size={19} />
          </button>
        </div>
      </form>
    </div>
  );
}
