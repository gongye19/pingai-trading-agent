import { test } from "node:test";
import assert from "node:assert/strict";
import { cryptoExample, homeData, marketOf } from "../../lib/local/demo.ts";
import { stockExample } from "../../lib/local/stocks.ts";
import { prepare } from "../../lib/local/studio.ts";
import { combine, defaults, followed, preferences } from "../../lib/workspace/preferences.ts";

test("followed markets and interface language are independent preferences", () => {
  assert.deepEqual(preferences(null), defaults);
  assert.deepEqual(preferences({ interest: "unknown", language: "zh-CN" }), {
    interest: "stocks",
    language: "zh-CN",
  });
  assert.deepEqual(preferences({ interest: "both", language: "xx" }), {
    interest: "both",
    language: "en",
  });
  assert.deepEqual(followed("both"), ["stocks", "crypto"]);
});

const stocks = prepare(stockExample, "stocks"),
  crypto = prepare(cryptoExample, "crypto");
test("a unified workspace keeps legacy records, links and separate task IDs", () => {
  const right = structuredClone(crypto);
  right.trials[0].parent = "open-question";
  right.strategies[0].trialId = "open-question";
  const saved = structuredClone(right);
  const data = combine(stocks, right);
  for (const key of ["trials", "jobs", "notes", "strategies", "signals", "events"]) {
    assert.equal(data[key].length, stocks[key].length + right[key].length);
    assert.equal(new Set(data[key].map((x) => x.id)).size, data[key].length, key);
  }
  const draft = data.trials.find((t) => !t.stock && t.state === "Draft");
  assert.equal(data.strategies.find((s) => s.id === "eth").trialId, draft.id);
  assert.equal(data.trials.find((t) => t.id === "sample-ETH").parent, draft.id);
  assert.deepEqual(right, saved);
});
test("pre-account read flags become per-event read states when markets merge", () => {
  const data = combine({ ...stocks, read: true }, { ...crypto, read: false });
  assert.equal("read" in data, false);
  assert(data.events.filter((e) => e.market === "stocks").every((e) => e.seen === true));
  assert(data.events.filter((e) => e.market === "crypto").every((e) => e.seen === false));
  assert(data.events.every((e) => e.sample));
});
test("the overview scopes P&L, quotes, signals and activity without mutating the workspace", () => {
  const data = combine(stocks, crypto);
  const saved = structuredClone(data);
  for (const [m, source] of [
    ["stocks", stocks],
    ["crypto", crypto],
  ]) {
    const home = homeData(data, followed(m));
    assert.deepEqual(home.watch, source.watch);
    assert.deepEqual(home.signals, source.signals);
    assert.deepEqual(
      home.strategies.map((s) => s.pnl),
      source.strategies.map((s) => s.pnl),
    );
    assert(home.strategies.every((s) => marketOf(s.symbol) === m));
    assert.deepEqual(
      home.events.map((e) => e.id),
      source.events.map((e) => e.id),
    );
    assert(home.jobs.every((job) => job.market === m));
  }
  const both = homeData(data, followed("both"));
  for (const key of ["watch", "strategies", "events", "jobs", "signals"])
    assert.deepEqual(both[key], data[key]);
  assert.deepEqual(data, saved);
});

test("local profile rejects remote avatars and preserves known settings links", async () => {
  const { settingsTab } = await import("../../lib/workspace/preferences.ts");
  assert.deepEqual(preferences({ displayName: "  Alex  ", avatar: "https://example.com/photo.png" }), {
    ...defaults,
    displayName: "Alex",
  });
  assert.equal(preferences({ displayName: "a".repeat(60) }).displayName.length, 32);
  assert.equal(settingsTab("settings"), "profile");
  assert.equal(settingsTab("settings/connections"), "connections");
  assert.equal(settingsTab("settings/workspace"), "profile");
  assert.equal(settingsTab("settings/memory"), "profile");
  assert.equal(settingsTab("ai"), undefined);
});
