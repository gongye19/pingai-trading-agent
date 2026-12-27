import { test } from "node:test";
import assert from "node:assert/strict";
import { isExperimentRoute, routeView } from "../../lib/workspace/route-view.ts";

const data = {
  strategies: [{ id: "eth", symbol: "ETH" }],
  deployments: [{ paperId: "eth", previewId: "p1" }],
  trials: [{ id: "t1" }],
};
const draft = { id: "" };

test("routes resolve to their record, and unknown records say so", () => {
  assert.equal(routeView("strategy/eth", data, draft).view, "detail");
  assert.equal(routeView("strategy/nope", data, draft).view, "missing");
  assert.equal(routeView("deployment/p1", data, draft).view, "deployment");
  assert.equal(routeView("deployment/nope", data, draft).view, "missing");
  assert.equal(routeView("experiment/t1", data, draft).trial, data.trials[0]);
  assert.equal(routeView("experiment/new", data, draft).trial, draft);
  const missing = routeView("experiment/zzz", data, draft);
  assert.equal(missing.view, "experiment");
  assert.equal(missing.trial, undefined);
  assert.equal(routeView("experiments", data, draft).view, "experiments");
  assert.equal(routeView("signals", data, draft, "signals").view, "signals");
  assert.equal(routeView("unknown", data, draft).view, "overview");
});

test("experiments opened from the board return to the board", () => {
  assert.equal(routeView("experiment/t1", data, draft).returnTo, "experiments");
  assert.equal(routeView("experiment/t1/board", data, draft).returnTo, "strategies");
  assert.equal(routeView("experiment/t1/publish", data, draft).returnTo, "strategies");
  assert.equal(routeView("strategy/eth", data, draft).returnTo, "strategies");
});

test("Ideas and backtests share navigation without losing their distinct URLs", () => {
  for (const route of ["ideas", "experiments"]) {
    assert.equal(isExperimentRoute(route), true);
    assert.equal(routeView(route, data, draft, "experiments").view, route);
  }
  assert.equal(isExperimentRoute("experiment/t1"), true);
  assert.equal(isExperimentRoute("experiment/t1/board"), true);
  for (const route of ["strategies", "strategy/eth", "signals", "tracking"])
    assert.equal(isExperimentRoute(route), false);
});
