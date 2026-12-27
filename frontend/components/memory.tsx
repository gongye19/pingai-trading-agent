import { createContext, useContext, useState } from "react";
import { research } from "../lib/research";
import { flushSessions, type Identity } from "../lib/persist";
import type { Turn } from "../lib/sessions";
import { useText } from "./language";

export const IdentityContext = createContext<Identity>({ enabled: false });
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
                {login
                  ? tr("Create account", "注册账号")
                  : tr("Sign in instead", "已有账号，去登录")}
              </button>
            </div>
          </form>
        )}
        {error && <p role="alert">{error}</p>}
      </div>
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
                  const entry = await research<{ enabled: boolean; version: number; body: string }>(
                    "memories/" + r.id,
                  );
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
