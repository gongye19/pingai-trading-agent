import test from "node:test";
import assert from "node:assert/strict";
import { accounts, filledSize, pnl, pending, average } from "../../lib/local/accounts.ts";

const [paper, testnet] = accounts;
const cents = (value) => Math.round(value * 100);

test("paper cash and reserved orders reconcile independently of testnet collateral", () => {
  const market = paper.positions.reduce((sum, p) => sum + filledSize(p.entry) * p.mark, 0);
  assert.equal(cents(paper.equity), cents(market + paper.available + paper.margin));
  assert.equal(
    cents(paper.margin),
    cents(paper.orders.filter(pending).reduce((sum, o) => sum + o.price * (o.size - filledSize(o)), 0)),
  );
  assert.equal(testnet.currency, "USDC");
  assert.notEqual(testnet.withdrawable, testnet.available);
});
test("only executed sizes enter positions, including partial orders", () => {
  for (const a of accounts) {
    assert.equal(new Set(a.orders.map((o) => o.id)).size, a.orders.length);
    for (const o of a.orders) {
      assert.equal(pending(o), ["waiting", "open", "partial"].includes(o.state));
      if (o.state === "filled") assert.equal(filledSize(o), o.size);
      else if (o.state !== "partial") assert.equal(average(o), undefined);
    }
    for (const p of [...a.positions, ...a.closed]) {
      assert(a.orders.includes(p.entry) && filledSize(p.entry) > 0);
      if (p.exit) {
        assert(a.orders.includes(p.exit));
        assert.equal(p.exit.closeOf, p.entry.id);
        assert.equal(filledSize(p.exit), filledSize(p.entry));
        assert.equal(p.mark, average(p.exit));
      }
    }
  }
  const eth = testnet.positions.find((p) => p.entry.state === "partial");
  assert.equal(filledSize(eth.entry), 1);
  assert.equal(eth.entry.size - filledSize(eth.entry), 0.5);
  assert.equal(cents(average(eth.entry)), 325940);
  assert.equal(cents(pnl(eth)), 16246);
});
test("short returns and realized fees use the correct sign", () => {
  assert.equal(cents(pnl(testnet.positions.find((p) => p.entry.side === "sell"))), -2472);
  assert.deepEqual(
    testnet.closed.map((p) => cents(pnl(p))),
    [4049, -2165],
  );
});

test("local replay and Testnet samples never provide Mainnet balances", () => {
  assert.deepEqual(accounts.map(a => a.venue), ["local", "testnet"]);
});
