import { isIP } from "node:net";

type Env = Record<string, string | undefined>;
type Gateway =
  | { base: string; headers: Headers; publicSite: boolean; portCookie?: string; migrate?: boolean }
  | { status: 403 | 503; publicSite: boolean };

function origin(value: string | undefined) {
  if (!value) return;
  try {
    const url = new URL(value);
    // Reject userinfo, paths, queries, fragments, whitespace and ambiguous spellings.
    if (value === url.origin || value === url.origin + "/") return url;
  } catch {
    return;
  }
}

// Set by Railway at runtime. Never take this capability from browser headers.
function onRailway(env: Env) {
  return Object.keys(env).some((k) => k.startsWith("RAILWAY_"));
}

export function railwayResearch(env: Env = process.env) {
  return onRailway(env) && env.PINGAI_WORKSPACE_MODE !== "testnet";
}

// "prepare" is shared with pure notifications and research jobs. The API must
// additionally check target ownership and kind for all ID-based actions.
export function researchPreparation(body?: Uint8Array | string) {
  try {
    const action = JSON.parse(
      typeof body === "string" ? body : new TextDecoder("utf-8", { fatal: true }).decode(body),
    );
    return (
      ["alert", "task", "pause", "resume", "run", "delete"].includes(action?.kind) &&
      action.side == null &&
      action.executionMode == null
    );
  } catch {
    return false;
  }
}

// Server only. The target always comes from configuration, never an HTTP header.
// "page" is the server-rendered status probe, which has no browser API credentials.
export function gateway(input: Headers, method: string, env: Env = process.env): Gateway {
  const publicSite =
    env.PINGAI_PUBLIC_ORIGIN !== undefined ||
    env.PINGAI_SERVICE_TOKEN !== undefined ||
    onRailway(env);
  const denied = { status: 403, publicSite } as const;
  const missing = { status: 503, publicSite } as const;
  const host = input.get("host") ?? "";
  const source = input.get("origin");
  const headers = new Headers({ "X-PingAI": "workspace" });
  const base = origin(env.API_BASE_URL ?? (publicSite ? undefined : "http://127.0.0.1:8000"));
  if (!base || !["http:", "https:"].includes(base.protocol)) return missing;
  if (publicSite) {
    const site = origin(env.PINGAI_PUBLIC_ORIGIN);
    const token = env.PINGAI_SERVICE_TOKEN;
    if (
      !site ||
      site.protocol !== "https:" ||
      site.origin !== env.PINGAI_PUBLIC_ORIGIN ||
      !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.railway\.internal$/.test(base.hostname) ||
      !token ||
      !/^[!-~]{32,}$/.test(token)
    )
      return missing;
    const ip = input.get("x-real-ip") ?? "";
    if (
      host !== site.host ||
      !isIP(ip) ||
      ip.includes("%") ||
      ((source !== null || (method !== "GET" && method !== "page")) && source !== site.origin) ||
      (method !== "page" &&
        input.has("sec-fetch-site") &&
        input.get("sec-fetch-site") !== "same-origin")
    )
      return denied;
    headers.set("Origin", site.origin);
    headers.set("X-PingAI-Service", token);
    headers.set("X-PingAI-Client-IP", ip);
  } else {
    if (
      !["127.0.0.1", "localhost"].includes(base.hostname) ||
      !/^(localhost|127\.0\.0\.1)(:\d+)?$/.test(host) ||
      (source !== null && source !== "http://" + host && source !== "https://" + host)
    )
      return denied;
  }
  // Browsers share cookies across ports. Preserve the original loopback
  // workspace while another local build signs in against its own database.
  const port = publicSite ? undefined : host.split(":")[1];
  const portCookie = port && /^[0-9]{1,5}$/.test(port) ? "pingai_user_" + port : undefined;
  let migrate = false;
  if (method !== "page") {
    if (input.get("x-pingai") !== "workspace") return denied;
    headers.set("Content-Type", "application/json");
    const cookies = (input.get("cookie") ?? "").split(";").map((s) => s.trim());
    const scoped = portCookie ? cookies.filter((s) => s.startsWith(portCookie + "=")) : [];
    const name = "pingai_user";
    const session = scoped.length ? scoped : cookies.filter((s) => s.startsWith(name + "="));
    if (session.length > 1) return denied;
    const token = session[0]?.slice(session[0].indexOf("=") + 1);
    if (token && /^[\w-]{43}$/.test(token)) {
      headers.set("Cookie", name + "=" + token);
      migrate = !!portCookie && !scoped.length;
    }
    const workspace = input.get("x-workspace-id");
    if (workspace !== null) {
      if (!/^[\w-]{1,80}$/.test(workspace)) return denied;
      headers.set("X-Workspace-Id", workspace);
    }
  }
  return { base: base.origin, headers, publicSite, portCookie, migrate };
}

export function guestCookie(raw: string, secure: boolean) {
  const match = /^pingai_user=([\w-]{43}|""|)(?:;|$)/.exec(raw);
  if (!match) return;
  const age = Number(/;\s*Max-Age=(\d+)(?:;|$)/i.exec(raw)?.[1] ?? 0);
  const value = match[1].length === 43 ? match[1] : "";
  const lifetime =
    value && age > 0
      ? "; Max-Age=" + Math.min(age, 2592000)
      : !value || /;\s*Max-Age=0(?:;|$)/i.test(raw)
        ? "; Max-Age=0"
        : "";
  return (
    "pingai_user=" +
    value +
    "; Path=/api; HttpOnly; SameSite=Strict" +
    (secure ? "; Secure" : "") +
    lifetime
  );
}

// Check bytes while reading. Neither a missing length nor a compressed input
// can opt a public request into unbounded buffering.
export async function boundedBody(req: Request, path: string) {
  const limit = path === "sessions" ? 16 * 1024 * 1024 : path === "chat" ? 256 * 1024 : 64 * 1024;
  const length = req.headers.get("content-length");
  if (length !== null && (!/^\d+$/.test(length) || Number(length) > limit)) return null;
  const reader = req.body?.getReader();
  if (!reader) return undefined;
  let total = 0;
  let result = new Uint8Array(0);
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > limit) {
        void reader.cancel().catch(() => {});
        return null;
      }
      if (total > result.length) {
        const grown = new Uint8Array(Math.min(limit, Math.max(4096, total, result.length * 2)));
        grown.set(result);
        result = grown;
      }
      result.set(value, total - value.length);
    }
  } finally {
    reader.releaseLock();
  }
  return result.subarray(0, total);
}
