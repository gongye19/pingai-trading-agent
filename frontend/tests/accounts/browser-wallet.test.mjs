import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import {
  checkSigner,
  connectBrowser,
  reviewAgent,
  signAgent,
  watchWallet,
} from "../../lib/accounts/browser-wallet.ts";

const owner = "0x" + "1".repeat(40),
  agentAddress = "0x" + "2".repeat(40),
  signature = "0x" + "3".repeat(130);
function challenge() {
  const nonce = Date.now();
  const primaryType = "HyperliquidTransaction:ApproveAgent";
  const fields = (...list) => list.map(([name, type]) => ({ name, type }));
  return {
    id: "00000000-0000-4000-8000-000000000001",
    agentAddress,
    expiresAt: new Date(nonce + 300000).toISOString(),
    typedData: {
      primaryType,
      domain: {
        name: "HyperliquidSignTransaction",
        version: "1",
        chainId: 421614,
        verifyingContract: "0x" + "0".repeat(40),
      },
      types: {
        [primaryType]: fields(
          ["hyperliquidChain", "string"],
          ["agentAddress", "address"],
          ["agentName", "string"],
          ["nonce", "uint64"],
        ),
        EIP712Domain: fields(
          ["name", "string"],
          ["version", "string"],
          ["chainId", "uint256"],
          ["verifyingContract", "address"],
        ),
      },
      message: { hyperliquidChain: "Testnet", agentAddress, agentName: "PingAI-00000000", nonce },
    },
  };
}
function fixture() {
  const calls = [],
    wallet = new EventEmitter();
  const state = { chain: "0x66eee", address: owner, live: true, sign: () => signature };
  wallet.request = async ({ method, params }) => {
    calls.push({ method, params });
    if (method === "eth_accounts" || method === "eth_requestAccounts") return [state.address];
    if (method === "eth_chainId") return state.chain;
    if (method === "eth_signTypedData_v4") return state.sign();
    throw Error("Unexpected request");
  };
  return { wallet, calls, state, current: () => state.live };
}

test("read-only connection never signs; an explicit signature only authorizes the reviewed domain and agent", async () => {
  const session = fixture();
  assert.equal(await connectBrowser(session), owner);
  assert.deepEqual(
    session.calls.map((c) => c.method),
    ["eth_requestAccounts", "eth_accounts"],
  );
  const draft = challenge();
  assert.deepEqual(await signAgent(session, owner, draft), { id: draft.id, signature });
  const signs = session.calls.filter((c) => c.method === "eth_signTypedData_v4");
  assert.equal(signs.length, 1);
  assert.equal(signs[0].params[0], owner);
  assert.deepEqual(JSON.parse(signs[0].params[1]), draft.typedData);
});
test("unknown fields, unexpected types, non-Testnet domains, changed agent and stale requests fail before signing", async () => {
  for (const change of [
    (d) => (d.expiresAt = new Date(0).toISOString()),
    (d) => (d.id = "invalid"),
    (d) => (d.agentAddress = owner),
    (d) => (d.typedData.primaryType = "Order"),
    (d) => (d.typedData.domain.name = "Other"),
    (d) => (d.typedData.domain.verifyingContract = owner),
    (d) => (d.typedData.domain.chainId = 1),
    (d) => (d.typedData.message.hyperliquidChain = "Mainnet"),
    (d) => (d.typedData.message.agentName = "Unknown"),
    (d) => (d.typedData.message.agentName = "PingAI-0123abcd"),
    (d) => (d.typedData.message.agentAddress = owner),
    (d) => (d.typedData.message.nonce -= 900000),
    (d) => (d.typedData.message.order = true),
    (d) => d.typedData.types.EIP712Domain.reverse(),
    (d) => (d.typedData.types[d.typedData.primaryType][0].type = "address"),
  ]) {
    const session = fixture(),
      draft = challenge();
    change(draft);
    await assert.rejects(signAgent(session, owner, draft));
    assert(!session.calls.some((c) => c.method.includes("sign")));
  }
});
test("reject a change of account, chain, provider or connection even when the signature returns late", async () => {
  for (const event of ["accountsChanged", "chainChanged", "disconnect"]) {
    const session = fixture();
    const close = watchWallet(session.wallet, () => (session.state.live = false));
    session.state.sign = () => {
      session.wallet.emit(event);
      return signature;
    };
    await assert.rejects(signAgent(session, owner, challenge()), { issue: "changed" });
    close();
    assert.equal(session.wallet.listenerCount(event), 0);
  }
  for (const change of [{ chain: "0x1" }, { address: agentAddress }]) {
    const session = fixture();
    session.state.sign = () => {
      Object.assign(session.state, change);
      return signature;
    };
    await assert.rejects(signAgent(session, owner, challenge()));
    await assert.rejects(checkSigner(session, owner));
  }
});
test("wallet rejection, malformed signature and timeouts do not expose raw provider errors", async (t) => {
  const session = fixture();
  session.state.sign = () => {
    throw { code: 4001, message: "private payload" };
  };
  await assert.rejects(signAgent(session, owner, challenge()), { message: "cancelled" });
  session.state.sign = () => "bad";
  await assert.rejects(signAgent(session, owner, challenge()), { issue: "signature" });
  t.mock.timers.enable({ apis: ["setTimeout"] });
  session.wallet.request = () => new Promise(() => {});
  const pending = connectBrowser(session);
  t.mock.timers.tick(60001);
  await assert.rejects(pending, { issue: "timeout" });
});
