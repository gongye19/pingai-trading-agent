import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";
register(
  "data:text/javascript," +
    encodeURIComponent(
      'export function resolve(s,c,next){return next(s.startsWith(".")&&!s.endsWith(".ts")?s+".ts":s,c)}',
    ),
  import.meta.url,
);
const route = await import("../../app/api/v1/[...path]/route.ts");
const { checkApi } = await import("../../lib/api/status.ts");
const { GET: health } = await import("../../app/health/route.ts");
const origin = "https://site.example.test";
const config = {
  PINGAI_PUBLIC_ORIGIN: origin,
  API_BASE_URL: "http://api.railway.internal:8080",
  PINGAI_SERVICE_TOKEN: "s".repeat(48),
};
// Isolate simulated public and Railway deployments from the host environment.
for (const key of Object.keys(process.env)) if (key.startsWith("RAILWAY_")) delete process.env[key];
Object.assign(process.env, config);
const headers = {
  origin,
  host: "site.example.test",
  "X-Real-IP": "192.0.2.1",
  "X-PingAI": "workspace",
};
function send(path, method = "POST", body, extra = {}) {
  const nextUrl = new URL("/api/v1/" + path, origin);
  const req = new Request(nextUrl, { method, headers: { ...headers, ...extra }, body });
  return route[method](Object.assign(req, { nextUrl }));
}
test("route authenticates all upstream methods, filters headers and does not propagate redirects", async (t) => {
  const calls = [];
  const token = "t".repeat(43);
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, ...init });
    if (url.pathname.endsWith("status"))
      return Response.json({ status: "ok", network: "testnet", trading_enabled: false });
    if (url.pathname.endsWith("prepare"))
      return Response.redirect("https://other.example.test", 307);
    const out = new Headers({ "X-PingAI-Service": "hidden" });
    out.append("set-cookie", "unrelated=hidden");
    out.append("set-cookie", "pingai_user=" + token + "; Max-Age=60; Path=/");
    return Response.json({ enabled: true }, { headers: out });
  });
  assert.deepEqual(await health().json(), { ok: true });
  assert.equal(calls.length, 0);
  assert.equal((await send("wallet/agent/prepare", "GET")).status, 405);
  assert.equal((await send("wallet/agent", "POST")).status, 405);
  assert.equal((await send("wallet/agent/private", "POST")).status, 404);
  assert.equal((await send("chat", "POST", "a".repeat(256 * 1024 + 1))).status, 413);
  assert.equal(calls.length, 0);
  assert.equal((await checkApi(new Headers(headers))).api, "ready");
  const response = await send("identity", "POST", undefined, {
    "X-PingAI-Service": "spoof",
    "X-PingAI-Client-IP": "bogus",
    authorization: "ignored",
  });
  assert.equal(
    response.headers.get("set-cookie"),
    "pingai_user=" + token + "; Path=/api; HttpOnly; SameSite=Strict; Secure; Max-Age=60",
  );
  assert.equal(response.headers.has("X-PingAI-Service"), false);
  assert.equal((await send("wallet/agent", "GET")).headers.has("set-cookie"), false);
  assert.equal((await send("wallet/agent/prepare", "POST", "{}")).status, 503);
  await send("runs/00000000-0000-4000-8000-000000000001", "DELETE");
  assert.equal(calls.length, 5);
  for (const call of calls) {
    assert.equal(call.url.origin, config.API_BASE_URL);
    assert.equal(call.redirect, "error");
    assert.equal(call.headers.get("x-pingai-service"), config.PINGAI_SERVICE_TOKEN);
    assert.equal(call.headers.get("x-pingai-client-ip"), "192.0.2.1");
    assert.equal(call.headers.get("x-pingai"), "workspace");
    assert.equal(call.headers.get("origin"), origin);
    assert(!call.headers.has("authorization"));
  }
});

test("the strategy proxy only accepts performance POST requests", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, ...init });
    return Response.json({ ok: true });
  });
  assert.equal((await send("strategy/advice", "POST")).status, 404);
  const path = "strategy/performance";
  assert.equal((await send(path, "GET")).status, 405);
  assert.equal((await send(path, "DELETE")).status, 405);
  const reply = await send(path, "POST", "{}");
  assert.equal(reply.status, 200);
  assert.equal(reply.headers.get("cache-control"), "no-store");
  const call = calls.at(-1);
  assert.equal(call.url.pathname, "/api/v1/" + path);
  assert.equal(call.headers.get("x-pingai-service"), config.PINGAI_SERVICE_TOKEN);
  assert.equal(call.method, "POST");
  assert.equal((await send("strategy/publish", "POST")).status, 404);
  assert.equal(calls.length, 1);
});

test("any Railway marker disables identity changes and execution without disabling research", async (t) => {
  process.env.RAILWAY_EXAMPLE = "";
  t.after(() => {
    delete process.env.RAILWAY_EXAMPLE;
  });
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {
    calls.push(url.pathname);
    return Response.json({ ok: true });
  });
  for (const path of [
    "account",
    "account/inspect",
    "account/prepare",
    "account/confirm",
    "account/controls",
    "wallet",
    "wallet/agent",
    "wallet/agent/prepare",
    "wallet/agent/confirm",
    "wallet/agent/disable",
    "trade",
    "advanced/list",
    "advanced/preview",
    "advanced/confirm",
    "advanced/cancel",
    "strategy/performance",
    "register",
    "login",
    "logout",
    "chat/approve",
  ]) {
    for (const method of ["POST", "GET", "DELETE"])
      assert.equal((await send(path, method)).status, 403, path);
  }
  for (const body of [
    { kind: "publish", executionMode: "testnet" },
    { kind: "order" },
    { kind: "alert", side: "buy" },
    { kind: "cancel" },
    { kind: "unknown" },
    null,
  ])
    assert.equal((await send("prepare", "POST", JSON.stringify(body))).status, 403);
  assert.equal(calls.length, 0);
  for (const path of [
    "identity",
    "sessions",
    "chat",
    "chat/stop",
    "command",
    "read",
    "alert-replay",
  ])
    assert.equal((await send(path, "POST", "{}")).status, 200, path);
  for (const path of ["operations", "market/search?q=ETH", "market/chart?symbol=hl:ETH"])
    assert.equal((await send(path, "GET")).status, 200, path);
  for (const kind of ["alert", "task", "pause", "resume", "run", "delete"])
    assert.equal((await send("prepare", "POST", JSON.stringify({ kind }))).status, 200, kind);
  assert.equal(calls.length, 16);
});

test("port sessions migrate only after a verified read and clear on logout", async (t) => {
  for (const k of Object.keys(config)) delete process.env[k];
  t.after(() => Object.assign(process.env, config));
  const token = "p".repeat(43);
  const cookie = "pingai_user=" + token;
  const scoped = "pingai_user_3100=" + token;
  const local = (path, cookies = cookie, port = 3100) => send(path,
    path === "operations" ? "GET" : "POST", undefined,
    { host: "localhost:" + port, origin: "http://localhost:" + port, cookie: cookies });
  let code = 200;
  const received = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    received.push(init.headers.get("cookie"));
    const output = new Headers();
    if (url.pathname.endsWith("/login")) output.set("set-cookie", cookie + "; Max-Age=90");
    if (url.pathname.endsWith("/logout")) output.set("set-cookie", 'pingai_user=""; Max-Age=0');
    return Response.json({}, { headers: output, status: code });
  });
  code = 401;
  assert.equal((await local("operations")).headers.has("set-cookie"), false);
  code = 200;
  assert.equal((await local("operations")).headers.get("set-cookie"),
    scoped + "; Path=/api; HttpOnly; SameSite=Strict");
  assert.equal((await local("operations", scoped + "; pingai_user=" + "q".repeat(43)))
    .headers.has("set-cookie"), false);
  assert.equal(received.at(-1), cookie);
  assert.match((await local("login")).headers.getSetCookie()[1], /pingai_user_3100=.*Max-Age=90/);
  const cleared = (await local("logout")).headers.getSetCookie();
  assert.equal(cleared.length, 2);
  assert.ok(cleared.every(c => c.endsWith("Max-Age=0")));
});

test("workspace probe requires same-site headers and never forwards a visitor or workspace", async (t) => {
  const { GET } = await import("../../app/api/status/route.ts");
  const fetch = t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url.pathname, "/api/v1/status");
    assert(!init.headers.has("cookie"));
    assert(!init.headers.has("x-workspace-id"));
    return Response.json({ status: "ok", network: "testnet", trading_enabled: false });
  });
  const probe = (extra) => GET(new Request(origin + "/api/status", {
    headers: { ...headers, ...extra },
  }));
  assert.equal((await probe({ "X-PingAI": "" })).status, 403);
  assert.equal((await probe({ "Sec-Fetch-Site": "cross-site" })).status, 403);
  assert.equal(fetch.mock.callCount(), 0);
  const response = await probe({ cookie: "pingai_user=" + "a".repeat(43), "X-Workspace-Id": "owner" });
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), { publicSite: true, api: "ready" });
  assert.equal(fetch.mock.callCount(), 1);
});

test("failed or malformed workspace probes cannot open an offline demo", async (t) => {
  const { workspaceStatus } = await import("../../lib/api/workspace-status.ts");
  const fetch = t.mock.method(globalThis, "fetch", async () => Response.json({ api: "ready" }));
  const unavailable = { api: "offline", publicSite: true, failure: 503 };
  assert.deepEqual(await workspaceStatus(), unavailable);
  fetch.mock.mockImplementation(async () => { throw new TypeError("offline"); });
  assert.deepEqual(await workspaceStatus(), unavailable);
});

test("public watchlist discovery and news accept only a single scoped GET parameter", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, init });
    return Response.json({ results: [] });
  });
  for (const path of ["market/news?symbol=hl:BTC", "market/news?symbol=BTC&symbol=ABC",
    "market/symbols?q=xyz:NVDA", "market/symbols?q=%20", "market/news?q=NVDA",
    "market/symbols?q=NVDA&next=x", "market/symbols?q=" + "A".repeat(41)]) {
    assert.equal((await send(path, "GET")).status, 422, path);
  }
  for (const method of ["POST", "DELETE"])
    assert.equal((await send("market/news?symbol=NVDA", method)).status, 405);
  assert.equal(calls.length, 0);
  for (const path of ["market/news?symbol=BTC-USD", "market/symbols?q=Nvidia",
    "market/search?q=xyz%3ANVDA"]) assert.equal((await send(path, "GET")).status, 200);
  assert.deepEqual(calls.map(c => c.url.search), ["?symbol=BTC-USD", "?q=Nvidia", "?q=xyz%3ANVDA"]);
  for (const { init } of calls) {
    assert.equal(init.redirect, "error");
    assert.equal(init.cache, "no-store");
  }
});

test("Railway Testnet forwards the local workspace routes with the public gateway intact", async (t) => {
  process.env.RAILWAY_PROJECT_ID = "test";
  t.after(() => {
    delete process.env.RAILWAY_PROJECT_ID;
    delete process.env.PINGAI_WORKSPACE_MODE;
  });
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, ...init });
    return Response.json({ ok: true });
  });
  process.env.PINGAI_WORKSPACE_MODE = "other";
  assert.equal((await send("account", "GET", undefined, { "X-Workspace-Mode": "testnet" })).status, 403);
  process.env.PINGAI_WORKSPACE_MODE = "testnet";
  for (const path of ["account", "wallet/agent", "account/controls", "advanced/list"])
    assert.equal((await send(path, "GET")).status, 200);
  for (const path of ["wallet", "wallet/agent/prepare", "chat/approve", "strategy/performance", "trade", "prepare"])
    assert.equal((await send(path, "POST", '{"kind":"order"}')).status, 200);
  assert.equal((await send("account", "GET", undefined, { origin: "https://other.example" })).status, 403);
  assert.equal(calls.length, 10);
  for (const c of calls) assert.equal(c.headers.get("x-pingai-service"), config.PINGAI_SERVICE_TOKEN);
});
