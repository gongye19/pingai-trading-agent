import test from "node:test";
import assert from "node:assert/strict";
import {
  matchesOutcome,
  backtestRules,
  trialStamp,
} from "../../components/experiments/backtest-options.ts";

test("P&L filters use the main completed report, including zero and excluding missing results", () => {
  const trial = (net, state = "Completed") => ({ state, result: { net }, recent: { net: 100 } });
  const rows = [
    trial(0.25),
    trial(-1),
    trial(0),
    trial(-8, "Failed"),
    trial(10, "Running"),
    trial(NaN),
    { state: "Completed" },
    { state: "Cancelled" },
  ];
  const shown = (filter) => rows.filter((row) => matchesOutcome(row, filter));
  assert.deepEqual(shown("all"), rows);
  assert.deepEqual(shown("profit"), [rows[0]]);
  assert.deepEqual(shown("loss"), [rows[1]]);
  assert.deepEqual(shown("flat"), [rows[2]]);
});

test("rule drafts ask for a window before testing and separate the lookback from the holding period", () => {
  for (const zh of [false, true]) {
    const [btc, eth] = backtestRules((en, cn) => (zh ? cn : en));
    assert.match(btc.trigger, zh ? /BTC.*最高收盘价/ : /BTC.*highest close/);
    assert.match(eth.trigger, zh ? /ETH.*平均收盘价.*5%/ : /ETH.*5%.*average close/);
    for (const { draft, trigger } of [btc, eth]) {
      assert.match(
        draft,
        zh ? /^请先问我.*时间区间，等我回答/ : /^First ask me.*window.*wait for my reply/,
      );
      assert.ok(draft.includes(trigger));
      assert.match(trigger, zh ? /此前 20 个交易日/ : /previous 20 sessions/);
      assert.match(draft, zh ? /持有 5 个交易日/ : /after 5 sessions/);
      assert.match(draft, zh ? /不发布，不下单/ : /Do not publish or send orders/);
    }
  }
});

test("older records without dates never pass undefined to the Chinese formatter", () => {
  const format = (s) => s.replace("Dec", "12月");
  assert.equal(trialStamp(undefined, format), "");
  assert.equal(trialStamp("", format), "");
  assert.equal(trialStamp("Dec 27", format), " · 12月 27");
});
