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
  const path = req.nextUrl.pathname.slice("/api/research/".length);
  if (
    !/^(operations|account|wallet|prepare|command|trade|read|identity|register|login|logout|sessions|memories|memories\/(?:search|delete|[a-f0-9-]{36})|model|chat|runs\/[a-f0-9-]{36})$/.test(
      path,
    )
  )
    return new Response(null, { status: 404 });
  const endpoint = new URL(
    "/api/v1/research/" + path,
    process.env.API_BASE_URL ?? "http://127.0.0.1:8000",
  );
  if (!["127.0.0.1", "localhost"].includes(endpoint.hostname))
    return new Response(null, { status: 403 });
  const cookies = ["pingai_research", "pingai_user"].flatMap((name) => {
    const value = req.cookies.get(name)?.value;
    return value && /^[\w-]{43}$/.test(value) ? [name + "=" + value] : [];
  });
  const headers = new Headers({ "Content-Type": "application/json", "X-PingAI": "workspace" });
  if (cookies.length) headers.set("cookie", cookies.join("; "));
  const workspace = req.headers.get("x-workspace-id");
  if (workspace) headers.set("x-workspace-id", workspace);
  try {
    const res = await fetch(endpoint, {
      method: req.method,
      headers,
      body: req.method === "POST" ? await req.text() : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(105000),
    });
    const out = new Headers({ "Cache-Control": "no-store", "Content-Type": "application/json" });
    const cookie = res.headers.get("set-cookie");
    if (cookie) out.set("set-cookie", cookie);
    return new Response(res.body, { status: res.status, headers: out });
  } catch {
    return new Response(null, { status: 503 });
  }
}
export { forward as GET, forward as POST, forward as DELETE };
