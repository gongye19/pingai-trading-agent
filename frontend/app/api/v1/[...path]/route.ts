import { NextRequest } from "next/server";

// Local development only. Forward just this browser's session, never other cookies.
async function forward(req: NextRequest) {
  const host = req.headers.get("host") ?? "";
  const origin = req.headers.get("origin");
  if (
    !/^(localhost|127\.0\.0\.1)(:\d+)?$/.test(host) ||
    (origin && origin !== "http://" + host && origin !== "https://" + host) ||
    req.headers.get("x-pingai") !== "workspace"
  )
    return new Response(null, { status: 403 });
  const path = req.nextUrl.pathname.slice("/api/v1/".length);
  if (
    !/^(operations|alert-replay|account|wallet|prepare|command|trade|read|identity|register|login|logout|sessions|memories|memories\/(?:search|delete|[a-f0-9-]{36})|model|chat|chat\/approve|chat\/stop|runs\/[a-f0-9-]{36}|market\/chart|market\/search)$/.test(
      path,
    )
  )
    return new Response(null, { status: 404 });
  if (path === "chat/stop" && req.method !== "POST") return new Response(null, { status: 405 });
  // Only market reads take a query: a Yahoo ticker or hl:<Testnet coin> with a known
  // range, or short search text.
  let query = "";
  if (path === "market/chart") {
    const symbol = req.nextUrl.searchParams.get("symbol") ?? "";
    const range = req.nextUrl.searchParams.get("range") ?? "1D";
    if (
      req.method !== "GET" ||
      !(
        /^\^?[A-Za-z0-9][A-Za-z0-9.=-]{0,14}$/.test(symbol) ||
        /^hl:[A-Za-z0-9@][A-Za-z0-9:/._-]{0,39}$/.test(symbol)
      ) ||
      !["1D", "7D", "30D", "90D", "5Y"].includes(range)
    )
      return new Response(null, { status: 422 });
    query = "?" + new URLSearchParams({ symbol, range });
  } else if (path === "market/search") {
    const q = req.nextUrl.searchParams.get("q") ?? "";
    if (req.method !== "GET" || !q.trim() || !/^[A-Za-z0-9 .:/@_-]{1,40}$/.test(q))
      return new Response(null, { status: 422 });
    query = "?" + new URLSearchParams({ q });
  }
  const endpoint = new URL(
    "/api/v1/" + path + query,
    process.env.API_BASE_URL ?? "http://127.0.0.1:8000",
  );
  if (!["127.0.0.1", "localhost"].includes(endpoint.hostname))
    return new Response(null, { status: 403 });
  const session = req.cookies.get("pingai_user")?.value;
  const headers = new Headers({ "Content-Type": "application/json", "X-PingAI": "workspace" });
  const chat = req.method === "POST" && (path === "chat" || path === "chat/approve");
  if (chat && req.headers.get("accept")?.includes("application/x-ndjson"))
    headers.set("Accept", "application/x-ndjson");
  if (session && /^[\w-]{43}$/.test(session)) headers.set("cookie", "pingai_user=" + session);
  const workspace = req.headers.get("x-workspace-id");
  if (workspace) headers.set("x-workspace-id", workspace);
  try {
    const res = await fetch(endpoint, {
      method: req.method,
      headers,
      body: req.method === "POST" ? await req.text() : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.any([req.signal, AbortSignal.timeout(140000)]),
    });
    const out = new Headers({ "Cache-Control": "no-store", "Content-Type": "application/json" });
    // Keep the upstream stream intact. A legacy server can still return one JSON reply.
    if (chat && res.headers.get("content-type")?.startsWith("application/x-ndjson")) {
      out.set("Content-Type", "application/x-ndjson; charset=utf-8");
      out.set("Cache-Control", "no-store, no-transform");
      out.set("X-Accel-Buffering", "no");
    }
    const cookie = res.headers.get("set-cookie");
    if (cookie) out.set("set-cookie", cookie);
    return new Response(res.body, { status: res.status, headers: out });
  } catch {
    return new Response(null, { status: 503 });
  }
}
export { forward as GET, forward as POST, forward as DELETE };
