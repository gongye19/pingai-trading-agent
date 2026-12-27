import { test } from "node:test";
import assert from "node:assert/strict";
import { plotDate } from "../../components/shared/plot-date.ts";

test("11 five-minute prices retain their own timestamps at every point and axis tick", () => {
  const dates = Array.from({ length: 11 }, (_, i) =>
    new Date(Date.UTC(2026, 11, 27, 17, 10 + 5 * i)).toISOString().slice(11, 16),
  );
  const at = (fraction) => plotDate(dates, dates.length, fraction);
  assert.equal(at(2 / 10), "17:20");
  assert.deepEqual(dates.map((_, i) => at(i / 10)), dates);
  assert.deepEqual(Array.from({ length: 6 }, (_, i) => at(i / 5)), [
    "17:10", "17:20", "17:30", "17:40", "17:50", "18:00",
  ]);
});

test("two prices round to the closest timestamp including both endpoints", () => {
  const dates = ["09:30", "09:35"];
  assert.deepEqual([0, 0.49, 0.5, 1].map((f) => plotDate(dates, 2, f)), [
    "09:30", "09:30", "09:35", "09:35",
  ]);
});

test("backtest initial balance shares the first candle date without shifting later closes", () => {
  const dates = ["2026-12-23", "2026-12-24", "2026-12-28"];
  const at = (fraction) => plotDate(dates, dates.length + 1, fraction);
  assert.deepEqual([0, 1 / 3, 2 / 3, 1].map(at), [dates[0], ...dates]);
  assert.deepEqual([0, 0.2, 0.4, 0.6, 0.8, 1].map(at), [
    dates[0], dates[0], dates[0], dates[1], dates[1], dates[2],
  ]);
});
