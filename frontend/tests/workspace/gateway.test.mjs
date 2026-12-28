import { test } from "node:test";
import assert from "node:assert/strict";
import { boundedBody, gateway, guestCookie } from "../../lib/api/gateway.ts";

const site = "https://web.example.test";
const config = {
  PINGAI_PUBLIC_ORIGIN: site,
  PINGAI_SERVICE_TOKEN: "S".repeat(32),
  API_BASE_URL: "http://api.railway.internal:8080",
};
const fields = {
  host: "web.example.test",
  origin: site,
  "x-real-ip": "2001:db8::1",
  "x-pingai": "workspace",
};
const session = "pingai_user=" + "t".repeat(43);
const access = (headers = {}, method = "POST", env = {}) =>
  gateway(new Headers({ ...fields, ...headers }), method, { ...config, ...env });

test("public API reconstructs only approved headers from a single edge address", () => {
  const request = access({
    "x-pingai-service": "browser",
    "x-pingai-client-ip": "203.0.113.8",
    "x-forwarded-for": "198.51.100.7",
    authorization: "never",
    cookie: "other=private; " + session,
    "x-workspace-id": "w",
  });
  assert.equal(request.base, config.API_BASE_URL);
  assert.deepEqual(Object.fromEntries(request.headers), {
    "content-type": "application/json",
    "x-pingai": "workspace",
    "x-pingai-service": config.PINGAI_SERVICE_TOKEN,
    "x-pingai-client-ip": fields["x-real-ip"],
    origin: site,
    cookie: session,
    "x-workspace-id": "w",
  });
  const page = gateway(
    new Headers({ host: fields.host, "x-real-ip": "192.0.2.2", cookie: session }),
    "page",
    config,
  );
  assert.equal(page.headers.has("cookie"), false);
  assert.equal(page.headers.get("x-pingai-service"), config.PINGAI_SERVICE_TOKEN);
});

test("missing or ambiguous origin, Host, IP, CSRF, and cross-site reads are denied", () => {
  for (const h of [
    { host: "other.test" },
    { host: fields.host + ":443" },
    { origin: "null" },
    { origin: site + "/" },
    { origin: "https://other.test" },
    { "x-real-ip": "::1, ::2" },
    { "x-real-ip": "127.0.0.1:8" },
    { "x-real-ip": "fe80::2%eth0" },
    { "x-pingai": "wrong" },
    { "sec-fetch-site": "cross-site" },
    { cookie: session + "; " + session },
  ])
    assert.equal(access(h).status, 403);
  for (const name of Object.keys(fields)) {
    const input = new Headers(fields);
    input.delete(name);
    assert.equal(gateway(input, "DELETE", config).status, 403);
    assert.equal(gateway(input, "POST", config).status, 403);
    if (name === "origin") assert.equal(gateway(input, "GET", config).base, config.API_BASE_URL);
  }
});
test("no public credentials on local or untrusted targets, Railway fails closed", () => {
  for (const API_BASE_URL of [
    "https://api.railway.internal.invalid",
    "http://localhost:8080",
    "https://api.railway.internal@host",
    "http://api.railway.internal/path",
    "http://railway.internal",
    "http://u:p@api.railway.internal",
    "ftp://api.railway.internal",
    undefined,
  ]) {
    assert.equal(access({}, "GET", { API_BASE_URL }).status, 503);
  }
  for (const PINGAI_PUBLIC_ORIGIN of [
    undefined,
    "",
    "http://web.example.test",
    site + "/path",
    site + "?q=1",
  ])
    assert.equal(access({}, "POST", { PINGAI_PUBLIC_ORIGIN }).status, 503);
  for (const PINGAI_SERVICE_TOKEN of [undefined, "x".repeat(31), "非".repeat(32)])
    assert.equal(access({}, "GET", { PINGAI_SERVICE_TOKEN }).status, 503);
  const local = new Headers({
    host: "localhost:5000",
    "x-pingai": "workspace",
    "x-pingai-service": "browser",
    "x-real-ip": "192.0.2.1",
  });
  assert.equal(gateway(local, "GET", { RAILWAY_SERVICE_ID: "test" }).status, 503);
  const dev = gateway(local, "GET", {});
  assert(
    !dev.publicSite &&
      !dev.headers.has("x-pingai-service") &&
      !dev.headers.has("x-pingai-client-ip"),
  );
});
test("only the workspace cookie is returned with fixed scope and secure public flags", () => {
  assert.equal(
    guestCookie(session + "; Domain=other.test; Max-Age=60", true),
    session + "; Path=/api; HttpOnly; SameSite=Strict; Secure; Max-Age=60",
  );
  assert.equal(guestCookie("other=secret", true), undefined);
  assert.match(guestCookie('pingai_user=""; Max-Age=0', true), /Max-Age=0/);
  assert(!guestCookie(session, false).includes("Secure"));
});
test("read limits count bytes across chunks without trusting Content-Length", async () => {
  const post = (sizes, length) =>
    new Request("http://example.test", {
      method: "POST",
      headers: length ? { "content-length": length } : {},
      duplex: "half",
      body: new ReadableStream({
        start(c) {
          for (const n of sizes) c.enqueue(new Uint8Array(n));
          c.close();
        },
      }),
    });
  for (const [path, limit] of [
    ["chat", 256 * 1024],
    ["chat/approve", 65536],
    ["wallet/agent/confirm", 65536],
    ["sessions", 16 * 1024 * 1024],
  ]) {
    assert.equal((await boundedBody(post([limit - 1, 1]), path)).length, limit);
    assert.equal(await boundedBody(post([limit, 1]), path), null);
    assert.equal(await boundedBody(post([1, limit], "1"), path), null);
    assert.equal(await boundedBody(post([1], String(limit + 1)), path), null);
  }
});

test("loopback workspaces keep their own session when another port sets a cookie", () => {
  const other = "pingai_user=" + "u".repeat(43);
  const local = (port, cookie) =>
    gateway(new Headers({ host: "127.0.0.1:" + port, "x-pingai": "workspace", cookie }), "GET", {});
  const browser = other + "; " + session.replace("user=", "user_3100=");
  assert.equal(local(3100, browser).headers.get("cookie"), session);
  assert.equal(local(3102, browser).headers.get("cookie"), other);
  assert.equal(local(3100, session).headers.get("cookie"), session);
  assert.equal(local(3100, browser + "; pingai_user_3100=oops").status, 403);
  assert.equal(local(3100, other + "; pingai_user_3100=bad").headers.has("cookie"), false);
  assert.equal(access({ cookie: browser }).headers.get("cookie"), other);
});
