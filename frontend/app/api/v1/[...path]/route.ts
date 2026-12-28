import type { NextRequest } from "next/server";
import { boundedBody, gateway, guestCookie, railwayResearch, researchPreparation } from "../../../../lib/api/gateway";

async function forward(req: NextRequest) {
  const access = gateway(req.headers, req.method);
  if ("status" in access) return new Response(null, { status: access.status });
  const { base, headers, publicSite, portCookie, migrate } = access;
  const path = req.nextUrl.pathname.slice("/api/v1/".length);
  if (
    !/^(operations|strategy\/performance|advanced\/(?:list|preview|confirm|cancel)|alert-replay|account(?:\/(?:controls|inspect|prepare|confirm))?|wallet(?:\/agent(?:\/(?:prepare|confirm|disable))?)?|prepare|command|trade|read|identity|register|login|logout|sessions|memories|memories\/(?:search|delete|[a-f0-9-]{36})|model|chat|chat\/approve|chat\/stop|runs\/[a-f0-9-]{36}|market\/(?:chart|search|symbols|news))$/.test(
      path,
    )
  )
    return new Response(null, { status: 404 });
  const researchOnly = railwayResearch();
  if (
    researchOnly &&
    /^(?:account|wallet|advanced|trade|strategy|register|login|logout|chat\/approve)(?:\/|$)/.test(path)
  )
    return new Response(null, { status: 403 });
  if (path.startsWith("strategy/") && req.method !== "POST")
    return new Response(null, { status: 405 });
  if (path.startsWith("advanced/") && req.method !== (path === "advanced/list" ? "GET" : "POST"))
    return new Response(null, { status: 405 });
  if (path.startsWith("account/") && req.method !== (path === "account/controls" ? "GET" : "POST"))
    return new Response(null, { status: 405 });
  if (path.startsWith("wallet/") && req.method !== (path === "wallet/agent" ? "GET" : "POST"))
    return new Response(null, { status: 405 });
  if (path === "chat/stop" && req.method !== "POST") return new Response(null, { status: 405 });
  // Only market reads take a query: a public ticker or hl:<Testnet coin> with a known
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
  } else if (path === "market/news" || path === "market/symbols") {
    if (req.method !== "GET") return new Response(null, { status: 405 });
    const news = path === "market/news";
    const key = news ? "symbol" : "q";
    const params = req.nextUrl.searchParams;
    const value = params.get(key) ?? "";
    const allowed = news ? /^\^?[A-Za-z0-9][A-Za-z0-9.=-]{0,14}$/ : /^[a-zA-Z0-9 .&'-]{1,40}$/;
    if (params.size !== 1 || !value.trim() || !allowed.test(value))
      return new Response(null, { status: 422 });
    query = "?" + new URLSearchParams({ [key]: value });
  } else if (path === "market/search") {
    const q = req.nextUrl.searchParams.get("q") ?? "";
    if (req.method !== "GET" || !q.trim() || !/^[A-Za-z0-9 .:/@_-]{1,40}$/.test(q))
      return new Response(null, { status: 422 });
    query = "?" + new URLSearchParams({ q });
  }
  const endpoint = new URL("/api/v1/" + path + query, base);
  const chat = req.method === "POST" && (path === "chat" || path === "chat/approve");
  if (chat && req.headers.get("accept")?.includes("application/x-ndjson"))
    headers.set("Accept", "application/x-ndjson");
  try {
    if (publicSite && req.headers.has("content-encoding"))
      return new Response(null, { status: 415 });
    const body =
      req.method === "POST" || req.method === "DELETE"
        ? publicSite
          ? await boundedBody(req, path)
          : await req.text()
        : undefined;
    if (body === null) return new Response(null, { status: 413 });
    if (researchOnly && path === "prepare" && !researchPreparation(body))
      return new Response(null, { status: 403 });
    const res = await fetch(endpoint, {
      method: req.method,
      headers,
      body,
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
    if (res.status >= 300 && res.status < 400) return new Response(null, { status: 503 });
    if (["identity", "register", "login", "logout"].includes(path) && res.ok) {
      for (const raw of res.headers.getSetCookie()) {
        const cookie = guestCookie(raw, publicSite);
        if (cookie) {
          out.set("set-cookie", cookie);
          if (portCookie) out.append("set-cookie", portCookie + cookie.slice(cookie.indexOf("=")));
        }
      }
    }
    // Adopt a legacy token only after the API has authenticated it. Never
    // refresh the lifetime on polls or copy an unverified identity request.
    if (migrate && portCookie && res.ok && req.method === "GET" &&
        (path === "sessions" || path === "operations")) {
      const cookie = guestCookie(headers.get("cookie") ?? "", false);
      if (cookie) out.set("set-cookie", portCookie + cookie.slice(cookie.indexOf("=")));
    }
    return new Response(res.body, { status: res.status, headers: out });
  } catch {
    return new Response(null, { status: 503 });
  }
}
export { forward as GET, forward as POST, forward as DELETE };
