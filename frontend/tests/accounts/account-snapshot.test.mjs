import assert from "node:assert/strict";
import test from "node:test";
import { accountRequests, accountSnapshot, displayAmount } from "../../lib/accounts/account-snapshot.ts";

const balance = (address, asOf = 1000) => ({
  address,
  network: "testnet",
  asOf,
  equity: "100",
  available: "87",
  margin: "13",
  positions: [],
  orders: [],
  history: [],
  fills: [],
});
const fail = async (status) => {
  throw Object.assign(new Error("Unavailable"), { status });
};

test("a return visit can immediately read the last value and join an in-flight refresh", async () => {
  const reader = accountSnapshot("first", "0xAa");
  assert.equal(reader.current().data, undefined);
  const previous = balance("0xaa");
  await reader.refresh(async () => previous);
  const { promise, resolve } = Promise.withResolvers();
  const refresh = reader.refresh(() => promise);
  assert.equal(reader.current().data, previous);
  assert.equal(
    reader.refresh(() => fail(503)),
    refresh,
  );
  resolve(balance("0xaa", 2000));
  assert.equal((await refresh).data.asOf, 2000);
  assert.equal(reader.current().failed, undefined);
});

test("a late reply does not escape its workspace, address or original binding", async () => {
  assert.equal(accountSnapshot(undefined, "0xa"), undefined);
  assert.equal(accountSnapshot("owner", null), undefined);
  const old = accountSnapshot("owner", "0xa");
  const { promise, resolve } = Promise.withResolvers();
  const waiting = old.refresh(() => promise);
  const changed = accountSnapshot("owner", "0xb");
  const other = accountSnapshot("guest", "0xa");
  const rebound = accountSnapshot("owner", "0xa");
  assert.notEqual(old.key, other.key);
  assert.notEqual(old.key, changed.key);
  await changed.refresh(async () => balance("0xb"));
  resolve(balance("0xa"));
  await waiting;
  assert.equal(changed.current().data.address, "0xb");
  assert.equal(other.current().data, undefined);
  assert.equal(rebound.current().data, undefined);
});

test("transient failures preserve the timestamp, invalid bindings and expired sessions clear the snapshot", async () => {
  const reader = accountSnapshot("first", "0xaa");
  assert.equal((await reader.refresh(() => fail(503))).data, undefined);
  const before = balance("0xaa");
  await reader.refresh(async () => before);
  for (const read of [
    () => fail(503),
    async () => balance("0xaa", 500),
    async () => ({ ...before, orders: null }),
  ]) {
    assert.deepEqual(await reader.refresh(read), { failed: true, data: before });
  }
  for (const read of [
    () => fail(401),
    () => fail(403),
    () => fail(409),
    async () => balance("0xbb"),
    async () => ({ ...before, network: "mainnet" }),
  ]) {
    await reader.refresh(async () => before);
    assert.deepEqual(await reader.refresh(read), { unverified: true });
    assert.equal(reader.current().data, undefined);
  }
  assert.deepEqual(await reader.refresh(async () => before), { data: before });
});

test("amounts round decimal strings, keep small nonzero values visible, and never invent missing balances", () => {
  assert.equal(displayAmount("1023.005"), "1,023.01");
  assert.equal(displayAmount("12345678901234567.126"), "12,345,678,901,234,567.13");
  assert.equal(displayAmount("0.000021"), "<0.01");
  assert.equal(displayAmount("-0.000021"), ">−0.01");
  assert.equal(displayAmount("0"), "0.00");
  assert.equal(displayAmount(""), "—");
  assert.equal(displayAmount(null), "—");
});

test("a first sync error keeps only this binding's requests, while lost identity hides all", async () => {
  const trades = [
    { address: "0xaa", id: 1 },
    { address: "0xbb", id: 2 },
  ];
  const reader = accountSnapshot("first", "0xaa");
  const transient = await reader.refresh(() => fail(503));
  assert.deepEqual(accountRequests(trades, reader.address, transient.unverified), [trades[0]]);
  const expired = await reader.refresh(() => fail(401));
  assert.deepEqual(accountRequests(trades, reader.address, expired.unverified), []);
  assert.deepEqual(accountRequests(trades, "0xcc"), []);
});

test("disconnected polling cannot hide a late revocation from an account subscriber", async () => {
  const trades = [{ address: "0xaa", id: "request" }];
  for (const result of [401, 403, 409, "mismatch", 503]) {
    const reader = accountSnapshot("first", "0xaa");
    const saved = { ...balance("0xaa"), orders: [{ oid: 7 }] };
    await reader.refresh(async () => saved);
    let rendered = reader.current();
    const unsubscribe = reader.subscribe(() => {
      rendered = reader.current();
    });
    const gate = Promise.withResolvers();
    const pending = reader.refresh(async () => {
      await gate.promise;
      return result === "mismatch" ? balance("0xbb") : fail(result);
    });
    // /operations fails while /account is pending. The polling effect has
    // stopped, so only the mounted view's subscription can clear the screen.
    await fail(503).catch(() => {});
    assert.equal(rendered.data, saved);
    gate.resolve();
    await pending;
    const visible = accountRequests(trades, reader.address, rendered.unverified);
    if (result === 503) {
      assert.deepEqual(rendered, { data: saved, failed: true });
      assert.equal(visible.length, 1);
    } else {
      assert.deepEqual(rendered, { unverified: true });
      assert.deepEqual(visible, []);
    }
    unsubscribe();
    const last = rendered;
    await reader.refresh(async () => saved);
    assert.equal(rendered, last);
  }
});
