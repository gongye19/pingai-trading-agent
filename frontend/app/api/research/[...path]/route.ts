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
  if (!/^(model|chat|runs\/[a-f0-9-]{36})$/.test(path)) return new Response(null, { status: 404 });
  const endpoint = new URL(
    "/api/v1/research/" + path,
    process.env.API_BASE_URL ?? "http://127.0.0.1:8000",
  );
  if (!["127.0.0.1", "localhost"].includes(endpoint.hostname))
    return new Response(null, { status: 403 });
  const session = req.cookies.get("pingai_research")?.value;
  const headers = new Headers({ "Content-Type": "application/json", "X-PingAI": "workspace" });
  if (session && /^[\w-]{43}$/.test(session)) headers.set("cookie", "pingai_research=" + session);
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
