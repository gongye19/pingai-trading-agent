import { createContext, useContext, useEffect, useState } from "react";
import { Bookmark, Check, Plus, Search } from "lucide-react";
import { research } from "../lib/research";
import { flushSessions, type Identity } from "../lib/persist";
import type { Turn } from "../lib/sessions";
import { useText } from "./language";

export const IdentityContext = createContext<Identity>({ enabled: false });
type Draft = NonNullable<Turn["suggestion"]>;
type Entry = Draft & {
  id: string;
  source: "settings" | "chat";
  version: number;
  enabled: boolean;
  updated_at: string;
};
const kinds = ["preference", "thesis", "lesson"] as const;
function useLabels() {
  const tr = useText();
  return {
    preference: tr("Preference", "偏好"),
    thesis: tr("Investment view", "投资观点"),
    lesson: tr("Lesson", "复盘经验"),
  };
}

export function LocalAccount() {
  const identity = useContext(IdentityContext),
    tr = useText();
  const [login, toggle] = useState(false),
    [busy, setBusy] = useState(false),
    [error, fail] = useState("");
  if (!identity.enabled) return null;
  async function submit(action: string, form?: HTMLFormElement) {
    setBusy(true);
    fail("");
    try {
      await flushSessions();
      await research(action, "POST", form ? Object.fromEntries(new FormData(form)) : undefined);
      localStorage.setItem("pingai-account-change", crypto.randomUUID());
      location.reload();
    } catch (e) {
      fail(
        e instanceof Error && e.message === "409"
          ? tr("Username unavailable.", "用户名不可用。")
          : tr("Check your username and password and try again.", "请检查用户名和密码后重试。"),
      );
      setBusy(false);
    }
  }
  return (
    <section className="setting-card">
      <div className="setting-body">
        <h2>{tr("Local account", "本地账号")}</h2>
        {identity.username ? (
          <div className="line">
            <b>{identity.username}</b>
            <button className="secondary" disabled={busy} onClick={() => void submit("logout")}>
              {tr("Sign out", "退出登录")}
            </button>
          </div>
        ) : (
          <form
            className="memory-form"
            onSubmit={(e) => {
              e.preventDefault();
              void submit(login ? "login" : "register", e.currentTarget);
            }}
          >
            <p>
              {login
                ? tr(
                    "Signing in replaces this guest session. Register first to keep access to it.",
                    "登录会切换工作区。要保留当前访客记录，请先为它注册账号。",
                  )
                : tr(
                    "Register to open these chats and memories in another browser. Guest access expires in 30 days.",
                    "注册后可跨浏览器恢复当前会话与记忆。访客凭证 30 天后过期。",
                  )}
            </p>
            <input
              required
              name="username"
              autoComplete="username"
              pattern="[a-zA-Z0-9_.\-]{3,40}"
              placeholder={tr(
                "Username · 3–40 letters, numbers, . _ -",
                "用户名 · 3–40 位英文字母、数字、. _ -",
              )}
            />
            <input
              required
              name="password"
              type="password"
              autoComplete={login ? "current-password" : "new-password"}
              minLength={10}
              maxLength={128}
              placeholder={tr("Password · at least 10 characters", "密码 · 至少 10 位")}
            />
            <div className="actions start">
              <button className="primary" disabled={busy}>
                {login ? tr("Sign in", "登录") : tr("Create account", "注册账号")}
              </button>
              <button
                type="button"
                className="subtle"
                onClick={() => {
                  toggle(!login);
                  fail("");
                }}
              >
                {login ? tr("Create account", "注册账号") : tr("Sign in instead", "已有账号，去登录")}
              </button>
            </div>
          </form>
        )}
        {error && <p role="alert">{error}</p>}
      </div>
    </section>
  );
}

function Editor({
  initial,
  done,
  cancel,
}: {
  initial: Draft & Partial<Entry>;
  done: () => void;
  cancel: () => void;
}) {
  const tr = useText(),
    labels = useLabels(),
    [error, fail] = useState(""),
    [busy, pending] = useState(false);
  const [id] = useState(() => initial.id ?? crypto.randomUUID());
  return (
    <form
      className="memory-form"
      onSubmit={async (e) => {
        e.preventDefault();
        pending(true);
        const form = new FormData(e.currentTarget);
        try {
          await research("memories", "POST", {
            id,
            body: form.get("body"),
            kind: form.get("kind"),
            enabled: initial.enabled ?? true,
            source: initial.source ?? "settings",
            version: initial.version ?? 0,
          });
          done();
        } catch (e) {
          fail(
            e instanceof Error && e.message === "409"
              ? tr("This memory changed. Reopen it to edit.", "记忆已有更新，请重新打开。")
              : tr(
                  "Could not save. Check your text and remove secrets.",
                  "保存失败，请检查文本，不要填写密钥。",
                ),
          );
          pending(false);
        }
      }}
    >
      <select aria-label={tr("Memory type", "记忆类型")} name="kind" defaultValue={initial.kind}>
        {kinds.map((k) => (
          <option key={k} value={k}>
            {labels[k]}
          </option>
        ))}
      </select>
      <textarea
        name="body"
        aria-label={tr("Memory text", "记忆内容")}
        placeholder={tr("What should PingAI remember?", "希望 PingAI 记住什么？")}
        defaultValue={initial.body}
        required
        maxLength={600}
        rows={3}
      />
      {error && <small role="alert">{error}</small>}
      <div className="actions start">
        <button className="primary" disabled={busy}>
          <Check size={14} />
          {tr("Save memory", "保存记忆")}
        </button>
        <button type="button" className="subtle" disabled={busy} onClick={cancel}>
          {tr("Cancel", "取消")}
        </button>
      </div>
    </form>
  );
}
export function MemorySuggestion({
  draft,
  resolve,
}: {
  draft: Draft;
  resolve: (saved: boolean) => void;
}) {
  const tr = useText();
  return (
    <section className="card run-card memory-suggestion">
      <strong>
        <Bookmark size={14} />
        {tr("Remember for future chats?", "在今后的对话中使用这条记忆？")}
      </strong>
      <Editor
        initial={{ ...draft, source: "chat" }}
        done={() => resolve(true)}
        cancel={() => resolve(false)}
      />
    </section>
  );
}
export function MemoryEvidence({ refs }: { refs: NonNullable<Turn["recall"]> }) {
  const tr = useText(),
    [items, show] = useState<string[]>([]);
  return (
    <div className="memory-evidence">
      <button
        className="subtle"
        onClick={async () =>
          show(
            await Promise.all(
              refs.map(async (r) => {
                try {
                  const entry = await research<Entry>("memories/" + r.id);
                  if (entry.enabled && entry.version === r.version) return entry.body;
                } catch {}
                return tr("Edited, paused or deleted", "已修改、停用或删除");
              }),
            ),
          )
        }
      >
        {tr("Memories used", "引用记忆")} · {refs.length}
      </button>
      {items.map((item, i) => (
        <p key={i}>{item}</p>
      ))}
    </div>
  );
}
export function MemoryPage() {
  const tr = useText(),
    labels = useLabels(),
    identity = useContext(IdentityContext);
  const [query, search] = useState(""),
    [entries, set] = useState<Entry[]>(),
    [counter, refresh] = useState(0),
    [editor, edit] = useState<Draft & Partial<Entry>>(),
    [error, fail] = useState(""),
    [history, show] = useState<{ id: string; revisions: Entry[] }>();
  useEffect(() => {
    if (!identity.enabled) return;
    let live = true;
    const timer = setTimeout(
      () => {
        research<Entry[]>("memories/search", "POST", { query })
          .then((rows) => {
            if (live) {
              set(rows);
              fail("");
            }
          })
          .catch(() => {
            if (live) fail(tr("Could not load memories.", "加载记忆失败。"));
          });
      },
      query ? 230 : 0,
    );
    return () => {
      clearTimeout(timer);
      live = false;
    };
    // Language is only used in the network error notice.
  }, [query, counter, identity.enabled]);
  function reload() {
    edit(undefined);
    show(undefined);
    refresh((n) => n + 1);
  }
  async function action(m: Entry, type: "toggle" | "delete" | "history") {
    try {
      if (type === "history") {
        show(history?.id === m.id ? undefined : await research("memories/" + m.id));
        return;
      }
      if (type === "delete") {
        if (
          !confirm(
            tr(
              "Permanently delete this memory and its revisions? Existing chat messages are kept.",
              "永久删除这条记忆和历史版本？已有聊天记录仍会保留。",
            ),
          )
        )
          return;
        await research("memories/delete", "POST", { id: m.id, version: m.version });
      } else {
        await research("memories", "POST", {
          body: m.body,
          kind: m.kind,
          source: m.source,
          id: m.id,
          version: m.version,
          enabled: !m.enabled,
        });
      }
      reload();
    } catch {
      fail(
        tr("Could not update. Refresh to check the latest version.", "更新失败，请刷新查看最新版本。"),
      );
    }
  }
  if (!identity.enabled)
    return <p>{tr("Start the local database to use memory.", "请启动本地数据库以使用记忆。")}</p>;
  return (
    <section className="setting-card">
      <div className="setting-body">
        <div className="line">
          <h2>{tr("Memory", "记忆")}</h2>
          <button className="primary" onClick={() => edit({ kind: "preference", body: "" })}>
            <Plus size={16} />
            {tr("Add memory", "新增记忆")}
          </button>
        </div>
        <p>
          {tr(
            "Confirmed memories can inform future Workspace conversations. They cannot authorize trades. Paused memories stay here.",
            "已确认的记忆可用于后续工作区对话，不能授权交易。停用后仍可在这里查看。",
          )}
        </p>
        <label className="memory-search">
          <Search size={16} />
          <input
            type="search"
            placeholder={tr("Search memories by keyword or meaning", "按关键词或含义搜索记忆")}
            value={query}
            onChange={(e) => search(e.target.value)}
          />
        </label>
        {editor && (
          <Editor
            key={editor.id ?? "new"}
            initial={editor}
            cancel={() => edit(undefined)}
            done={reload}
          />
        )}
        {error && <p role="alert">{error}</p>}
        {!entries?.length && !error && !editor && (
          <p className="empty">
            {entries
              ? query
                ? tr("No matching memories", "没有匹配的记忆")
                : tr("No memories yet", "还没有保存记忆")
              : tr("Loading…", "加载中…")}
          </p>
        )}
        {entries?.map((m) => (
          <article key={m.id} className="memory-row">
            <small>
              {labels[m.kind]} ·{" "}
              {m.source === "chat" ? tr("AI Workspace", "AI 工作区") : tr("Settings", "设置")} · v
              {m.version} · {new Date(m.updated_at).toLocaleDateString()}{" "}
              {!m.enabled && tr(" · Paused", " · 已停用")}
            </small>
            <p>{m.body}</p>
            <div className="actions start">
              <button onClick={() => edit(m)}>{tr("Edit", "编辑")}</button>
              <button onClick={() => void action(m, "toggle")}>
                {m.enabled ? tr("Pause", "停用") : tr("Resume", "启用")}
              </button>
              {m.version > 1 && (
                <button onClick={() => void action(m, "history")}>{tr("History", "历史版本")}</button>
              )}
              <button className="neg" onClick={() => void action(m, "delete")}>
                {tr("Delete", "删除")}
              </button>
            </div>
            {history?.id === m.id &&
              history.revisions.map((r) => (
                <p key={r.version}>
                  v{r.version} · {r.body}
                </p>
              ))}
          </article>
        ))}
      </div>
    </section>
  );
}
