import { test } from "node:test";
import assert from "node:assert/strict";
import { marketQuestion } from "../lib/demo.ts";
import { preferences, connectionSettings, emptyConnections } from "../lib/preferences.ts";

test("market questions compare visible symbols and respect the home market scope", () => {
  assert.deepEqual(marketQuestion("Which asset rose most?", ["stocks"]), ["TSLA"]);
  assert.deepEqual(marketQuestion("谁的跌幅最大？", ["crypto"]), ["SOL"]);
  assert.deepEqual(marketQuestion("对比苹果和英伟达", ["stocks"]), ["NVDA", "AAPL"]);
  assert.deepEqual(marketQuestion("Compare BTC and NVDA", ["crypto", "stocks"]), ["BTC", "NVDA"]);
  assert.deepEqual(marketQuestion("BTC price?", ["stocks"]), []);
  assert.deepEqual(marketQuestion("Tell me tomorrow's news", ["stocks"]), []);
});

test("only the public draft fields survive reload, never a signing option", () => {
  const connections = {
    provider: "Ollama",
    model: "local-model:7b",
    address: "0x" + "12".repeat(20),
    testnet: true,
  };
  assert.deepEqual(
    preferences({ connections: { ...connections, secret: "dummy", sign: true } }).connections,
    connections,
  );
  assert.deepEqual(connectionSettings({ ...connections, address: "invalid" }), {
    ...connections,
    address: "",
    testnet: false,
  });
  assert.deepEqual(
    connectionSettings({
      provider: "unknown",
      model: "bad",
      address: "0x" + "a".repeat(64),
      testnet: true,
    }),
    emptyConnections,
  );
  assert.equal(connectionSettings({ ...connections, model: "sk-invalid" }).model, "");
});
