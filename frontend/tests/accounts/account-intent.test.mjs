import assert from "node:assert/strict";
import { test } from "node:test";
import { balancePortion, reviewed, validIntent } from "../../lib/accounts/account-intent.ts";

const owner = "0x" + "a".repeat(40),
  validator = "0x" + "b".repeat(40),
  now = Date.now();
const draft = (intent) => ({
  id: "00000000-0000-4000-8000-000000000001",
  intent,
  address: owner,
  nonce: now,
  expiresAt: new Date(now + 120000).toISOString(),
});
const move = { kind: "toPerp", amount: "1.000001" };

test("account signing builds only Testnet user actions in the SDK field order", () => {
  for (const [intent, name, fields] of [
    [{ kind: "stake", amount: "1.01" }, "CDeposit", { wei: 101000000 }],
    [{ kind: "unstake", amount: "0.00000001" }, "CWithdraw", { wei: 1 }],
    [move, "UsdClassTransfer", { amount: move.amount, toPerp: true }],
    [{ ...move, kind: "toSpot" }, "UsdClassTransfer", { amount: move.amount, toPerp: false }],
    [
      { kind: "mode", mode: "portfolioMargin" },
      "UserSetAbstraction",
      { user: owner, abstraction: "portfolioMargin" },
    ],
    [
      { kind: "delegate", amount: "1.00000001", validator },
      "TokenDelegate",
      { validator, wei: 100000001, isUndelegate: false },
    ],
    [
      { kind: "undelegate", amount: "0.2", validator },
      "TokenDelegate",
      { validator, wei: 20000000, isUndelegate: true },
    ],
  ]) {
    const signed = reviewed(draft(intent), owner, intent, now);
    assert.equal(signed.primaryType, "HyperliquidTransaction:" + name);
    assert.deepEqual(signed.domain, {
      name: "HyperliquidSignTransaction",
      version: "1",
      chainId: 421614,
      verifyingContract: "0x" + "0".repeat(40),
    });
    assert.deepEqual(signed.message, { hyperliquidChain: "Testnet", ...fields, nonce: now });
    assert.deepEqual(
      signed.types[signed.primaryType].map((f) => f.name),
      Object.keys(signed.message),
    );
  }
});
test("account review rejects cross-account, stale and altered fields and opaque messages", () => {
  for (const change of [
    { address: validator },
    { intent: { ...move, amount: "2" } },
    { intent: { ...move, kind: "toSpot" } },
    { intent: { ...move, destination: owner } },
    { typedData: {} },
    { nonce: now + 30001 },
    { expiresAt: new Date(now - 100).toISOString() },
  ])
    assert.throws(() => reviewed({ ...draft(move), ...change }, owner, move, now));
  for (const bad of [
    { ...move, kind: "withdraw3" },
    { ...move, kind: "vaultTransfer" },
    { ...move, amount: "1e4" },
    { ...move, amount: "0" },
    { ...move, amount: "0.0000001" },
    { kind: "mode", mode: "other" },
    { kind: "delegate", validator: "0x" + "0".repeat(40), amount: "1" },
  ])
    assert.equal(validIntent(bad), false);
});

test("withdrawals target the reviewed owner on Testnet and use time, never a supplied destination", () => {
  const intent = { kind: "withdraw", amount: "1.05" };
  const data = reviewed(draft(intent), owner, intent, now);
  assert.equal(data.primaryType, "HyperliquidTransaction:Withdraw");
  assert.equal(data.domain.chainId, 421614);
  assert.deepEqual(data.message, {
    hyperliquidChain: "Testnet",
    destination: owner,
    amount: "1.05",
    time: now,
  });
  assert.deepEqual(
    data.types[data.primaryType].map((f) => [f.name, f.type]),
    [
      ["hyperliquidChain", "string"],
      ["destination", "string"],
      ["amount", "string"],
      ["time", "uint64"],
    ],
  );
  for (const change of [
    { destination: validator },
    { signatureChainId: "0x1" },
    { time: now },
    { amount: "1" },
  ]) {
    assert.throws(() => reviewed(draft({ ...intent, ...change }), owner, intent, now));
  }
});

test("balance shortcuts round down at the asset precision and reserve the withdrawal fee", () => {
  assert.equal(balancePortion("12.345679", "toSpot", 25), "3.086419");
  assert.equal(balancePortion("100", "toPerp", 50), "50");
  assert.equal(balancePortion("21.000001", "withdraw", 75), "15");
  assert.equal(balancePortion("2.00000003", "stake", 50), "1.00000001");
  assert.equal(balancePortion("1000.00", "delegate", 25), "250");
  for (const v of [undefined, "", "0", "2", "3", "-5", "NaN", "1e8"])
    assert.equal(balancePortion(v, "withdraw", 50), undefined);
  assert.equal(balancePortion("0.00000001", "unstake", 75), undefined);
});
