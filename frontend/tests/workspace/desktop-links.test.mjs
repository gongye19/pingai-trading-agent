import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import * as jsx from "react/jsx-runtime";
import ts from "typescript";
import { monitorName, monitorPage, signalLabel, signalUpdates } from "../../lib/signals/monitors.ts";
import { backgroundTasks } from "../../lib/chat/sessions.ts";

// Exercise the actual button handlers with fixed workspace records and no network.
function component(path, mocks, globals = {}) {
  const file = new URL("../../components/" + path, import.meta.url);
  const { outputText } = ts.transpileModule(readFileSync(file, "utf8"), {
    fileName: path,
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  });
  const exports = {};
  runInNewContext(outputText, {
    ...globals,
    exports,
    require: (id) => (id === "react/jsx-runtime" ? jsx : mocks),
  });
  return exports;
}

test("Signals View all always navigates, only a message opens its own record", async () => {
  const item = { id: "s", kind: "task", state: "active", spec: {} };
  const event = { id: 7, ref: item.id, kind: item.kind, title: "Report" };
  const ops = { items: [item], notifications: [] };
  const mocks = {
    useText: () => (en) => en,
    useOps: () => ops,
    useState: (v) => [v, () => {}],
    shownWatchlist: () => [],
    useCharts: () => ({}),
    delivery: () => ({ title: event.title }),
    signalUpdates,
  };
  const { Heading } = component("overview/overview.tsx", mocks);
  const { HomeSignals } = component("overview/home-signals.tsx", { ...mocks, Heading });
  const { HomeOverview } = component("overview/home.tsx", { ...mocks, HomeSignals });
  const calls = [];
  for (const notifications of [[], [event]]) {
    ops.notifications = notifications;
    const home = HomeOverview({
      data: { trials: [] },
      go: (page) => calls.push(page),
      openServer: (...args) => calls.push(args),
    });
    const preview = home.props.children.at(-1).props.children.find((el) => el.type === HomeSignals);
    const [heading, feed] = HomeSignals(preview.props).props.children;
    const button = Heading(heading.props).props.children.find((el) => el.type === "button");
    assert.ok(button && !button.props.disabled);
    button.props.onClick();
    if (notifications.length) await feed.props.children.flat().find((el) => el.type === "button").props.onClick();
  }
  assert.deepEqual(calls, ["signals", "signals", ["task", "s", 7]]);
});

test("opening a running task never cancels it, even with identical titles", () => {
  const { TaskStatus } = component("chat/background-tasks.tsx", {
    useText: () => (en) => en,
    useOps: () => ({}),
  });
  const idea = { id: "i", session_id: "s", kind: "idea", state: "active", spec: { title: "BTC" } };
  const trial = { id: "r", sessionId: "s", state: "Running", remote: { id: "r", plan: { name: "BTC" } } };
  const calls = [];
  const status = TaskStatus({
    tasks: backgroundTasks("s", [idea], [trial]),
    open: (task) => calls.push([task.kind, task.id]),
    stop: (t) => calls.push(["cancel", t.id]),
  });
  const [ideaButtons, runButtons] = status.props.children[0].map((row) =>
    row.props.children.filter((el) => el.type === "button"),
  );
  assert.equal(ideaButtons.length, 1);
  assert.equal(runButtons.length, 2);
  ideaButtons[0].props.onClick();
  runButtons[0].props.onClick();
  assert.deepEqual(calls, [["idea", "i"], ["trial", "r"]]);
  runButtons[1].props.onClick();
  assert.deepEqual(calls.at(-1), ["cancel", "r"]);
});

test("Overview shares the daily retry result between the chart and Market updates", () => {
  const daily = {
    data: { BTC: { error: "unavailable" } },
    retry() { daily.data.BTC = { chart: { symbol: "BTC", range: "1D" } }; },
  };
  const { HomeOverview } = component("overview/home.tsx", {
    useText: () => (en) => en,
    useOps: () => ({ items: [] }),
    useState: (v) => [v, () => {}],
    shownWatchlist: () => ["BTC"],
    useCharts: (symbols, range) => {
      assert.equal(range, "1D");
      assert.deepEqual(symbols, ["BTC"]);
      return daily;
    },
  });
  const home = HomeOverview({ data: { trials: [] } });
  const [chart, feed] = home.props.children.find((node) =>
    node?.props?.className === "dashboard home-grid").props.children;
  assert.equal(chart.props.daily.data.BTC.error, "unavailable");
  feed.props.daily.retry();
  assert.equal(chart.props.daily.data.BTC.chart.symbol, "BTC");
  assert.equal(chart.props.daily, feed.props.daily);
});

test("Overview guide fills its own editable new-chat draft without sending", () => {
  for (const zh of [false, true]) {
    const mocks = {
      useText: () => (en, cn) => zh ? cn : en,
      useState: (init) => [init(), () => {}],
    };
    const { Topbar } = component("workspace/topbar.tsx", mocks);
    const { ChatComposer } = component("chat/chat-composer.tsx", mocks);
    let text;
    const guide = (question) => { text = question; };
    const button = (view) => Topbar({ view, guide }).props.children[1].props.children
      .find((el) => el?.props?.["data-start-guide"] !== undefined);
    assert.equal(button("ai"), undefined);
    button("overview").props.onClick();
    assert.match(text, zh ? /PingAI.*第一步/ : /PingAI.*first step/);
    const drafts = new Map([["new", "unsent"], ["experiment", "analysis"], ["session-a", "follow-up"]]);
    const input = (key, sessionId) => ChatComposer({
      drafts, template: key && { key, text }, sessionId, send: () => assert.fail("auto-send"),
    }).props.children.at(-1).props.children[0].props;
    assert.equal(input("guide").autoFocus, true);
    assert.equal(input("guide").value, text);
    input("guide").onChange({ target: { value: "edited" } });
    assert.equal(input("guide").value, "edited");
    assert.equal(input().value, "unsent");
    assert.equal(input("experiment").value, "analysis");
    assert.equal(input(null, "a").value, "follow-up");
  }
});

test("the landing page defaults to English and waits for a workspace entry", () => {
  const mocks = {
    useEffect: () => {},
    useLayoutEffect: () => {},
    useState: (value) => [value, () => {}],
    useRef: () => ({ current: null }),
    workspaceStatus: () => assert.fail("unexpected probe"),
  };
  const { Landing } = component("landing/landing.tsx", mocks);
  const { Entry } = component("landing/entry.tsx", { ...mocks, Landing });
  const [activity, workspace] = Entry({ researchOnly: true }).props.children;
  assert.equal(activity.props.mode, "visible");
  const landing = activity.props.children;
  assert.equal(workspace, false);
  assert.equal(landing.type, Landing);
  assert.equal(Landing(landing.props).props.lang, "en");
});

test("Back restores the footer preview per history entry, a new homepage starts at the top", () => {
  let restore, index = 0;
  const history = {
    state: { router: "preserved" },
    replaceState(state) { this.state = state; },
  };
  const window = { scrollY: 0, scrollTo(x, y) { this.scrollY = y; } };
  const refs = [];
  let cursor = 0;
  const mocks = {
    useEffect() {},
    useLayoutEffect(fn) { restore = fn; },
    useRef: (current) => refs[cursor++] ??= { current },
    useState: (v) => typeof v === "number" ? [index, (i) => { index = i; }] : [v, () => {}],
  };
  const { screens } = component("landing/product-preview.tsx", mocks);
  const { Landing } = component("landing/landing.tsx", { ...mocks, screens }, {
    window, history, location: { hash: "" },
  });
  const render = () => {
    cursor = 0;
    return Landing({}).props.children[1].props.children;
  };
  render();
  restore();
  // The sidebar's hash-only return creates a fresh entry without router metadata.
  history.state = null;
  restore();
  render()[1].props.select(2);
  window.scrollY = 1032;
  render()[2].props.children.at(-1).props.onClick();
  const footer = history.state;
  assert.equal(footer.router, "preserved");
  history.state = null;
  restore();
  assert.equal(window.scrollY, 0);
  render()[1].props.select(1);
  render()[0].props.children[1].props.onClick();
  history.state = footer;
  restore();
  assert.equal(window.scrollY, 1032);
  assert.equal(render()[1].props.index, 2);
});

test("English and Chinese product previews use the same four local screens in either direction", () => {
  for (const zh of [false, true]) {
    let index = 0;
    const { ProductPreview } = component("landing/product-preview.tsx", {
      useRef: () => ({ current: null }),
      useEffect: () => {},
      useState: () => [true, () => {}],
    });
    const render = () => ProductPreview({ zh, index, select: (next) => { index = next; } });
    const shot = () => render().props.children[1].props.children[1].props.children[0].props.src;
    assert.equal(shot(), "/landing/overview.webp");
    for (const [i, name] of ["overview", "research", "backtest", "ideas"].entries()) {
      const tabs = render().props.children[0].props.children;
      tabs[i].props.onClick();
      assert.equal(shot(), "/landing/" + name + ".webp");
      assert.ok(readFileSync(new URL("../../public" + shot(), import.meta.url)).length > 0);
    }
    const key = (key) => render().props.onKeyDown({
      key,
      currentTarget: { querySelectorAll: () => Array(4).fill({ focus() {} }) },
      preventDefault() {},
    });
    key("ArrowRight");
    assert.equal(index, 0);
    key("ArrowLeft");
    assert.equal(index, 3);
  }
});

test("Overview only substitutes completed reports and active notification-only alerts after verification", () => {
  const alert = { id: "a", kind: "alert", state: "active", spec: { symbol: "ETH", direction: "above", threshold: 3000 } };
  const ops = { enabled: true, items: [
    alert, { ...alert, id: "paused", state: "paused" },
    { ...alert, id: "order", spec: { ...alert.spec, side: "buy" } },
    { ...alert, id: "receipt", execution: { id: "t" } },
  ], notifications: [] };
  const mocks = {
    useText: () => en => en, useOps: () => ops, signalUpdates, monitorName, monitorPage, signalLabel,
    publishedStrategy: i => i.kind === "strategy", money: n => String(n),
    serverTrial: t => t.remote?.id === t.id && !t.id.startsWith("sample-"),
  };
  const { HomeSignals } = component("overview/home-signals.tsx", mocks);
  const { HomeStrategies } = component("overview/home-strategies.tsx", mocks);
  const calls = [];
  const open = id => calls.push(id);
  const report = { id: "r", remote: { id: "r", plan: { name: "Test", symbol: "ETH" } },
    state: "Completed", result: { net: -15 }, window: 90 };
  const trials = [report, { ...report, archived: true }, { ...report, state: "Running" },
    { ...report, remote: undefined }, { ...report, result: undefined }];
  const signals = () => HomeSignals({ openMonitor: open }).props.children[1].props.children.flat().filter(el => el?.props?.["data-monitor"]);
  const strategies = () => HomeStrategies({ trials, go: open });
  for (const key of ["loading", "offline"]) {
    ops[key] = true;
    assert.equal(signals().length, 0);
    assert.equal(strategies().props.children[0].props.title, "Strategies");
    ops[key] = false;
  }
  assert.equal(signals().length, 1);
  signals()[0].props.onClick();
  const [heading, table] = strategies().props.children;
  assert.equal(heading.props.title, "Historical backtests");
  const rows = table.props.children[1];
  assert.equal(rows.length, 1);
  assert.equal(rows[0].props.children[1].props.children, "-15");
  rows[0].props.onClick();
  assert.deepEqual(calls, ["a", "experiment/r"]);
  ops.items.push({ kind: "strategy", id: "published", state: "active", spec: {}, result: {} });
  mocks.itemName = () => "Published";
  mocks.recentNet = () => [];
  assert.equal(strategies().props.children[0].props.title, "Strategies");
});

test("a read-only extension timeout explains the address fallback and never binds", async () => {
  const { WalletError } = await import("../../lib/accounts/browser-wallet.ts");
  for (const lang of [0, 1]) {
    const changes = [], calls = [];
    const { ReadOnlyConnection } = component("accounts/agent-access.tsx", {
      useState: (v) => [v, (next) => changes.push(next)],
      useEffect: () => {},
      useRef: (current) => ({ current }),
      useText: () => (...copy) => copy[lang],
      useOps: () => ({ refresh: () => calls.push("refresh") }),
      provider: () => ({}),
      WalletError,
      connectBrowser: async () => {
        calls.push("connect");
        throw new WalletError("timeout");
      },
      bindAddress: () => calls.push("bind"),
    });
    const wallet = ReadOnlyConnection().props.children.find((el) => el.type === "div").props.children;
    wallet.props.onClick();
    wallet.props.onClick();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls, ["connect"]);
    const message = changes.find(v => v?.includes("60"));
    assert.match(message, lang ? /公开地址.*无需签名/ : /public address.*no signature/);
    assert.equal(changes.at(-1), undefined);
  }
});

test("Historical examples are only fallback views for empty, verified public workspaces", () => {
  const ops = { enabled: true, items: [], notifications: [], researchOnly: true };
  function MarketExamples() {}
  const mocks = {
    MarketExamples, useText: () => en => en, useOps: () => ops, signalUpdates,
    publishedStrategy: () => false, serverTrial: () => false,
  };
  const { HomeSignals } = component("overview/home-signals.tsx", mocks);
  const { HomeStrategies } = component("overview/home-strategies.tsx", mocks);
  const children = () => [HomeSignals({}), HomeStrategies({ trials: [] })]
    .map(section => section.props.children[1]);
  assert.deepEqual(children().map(child => child.props.kind), ["signals", "strategies"]);
  for (const flag of ["offline", "loading"]) {
    ops[flag] = true;
    assert.ok(children().every(child => child.type !== MarketExamples));
    ops[flag] = false;
  }
  ops.researchOnly = false;
  assert.ok(children().every(child => child.type !== MarketExamples));
  assert.deepEqual(ops.items, []);
});

test("Published examples pair a historical threshold with a matching 90-day P&L", () => {
  const rows = JSON.parse(readFileSync(new URL("../../lib/market-examples.json", import.meta.url)));
  assert.equal(new Set(rows.map(r => r.symbol)).size, 4);
  for (const row of rows) {
    assert.ok(row.signal >= row.start && row.signal <= row.end && row.change <= -row.pct);
    assert.equal(Date.parse(row.end) - Date.parse(row.start), 89 * 86400000);
    assert.ok(row.observed > 0 && row.rebounds <= row.observed);
    assert.equal(row.points.length, 91);
    assert.equal(row.points.at(-1), row.net);
    assert.ok(row.entries >= row.exits && row.exits > 0);
  }
});

test("Testnet visitors keep historical examples on Overview without replacing the workspace", () => {
  const ops = { enabled: true, items: [], notifications: [], researchOnly: false, publicSite: true };
  function MarketExamples() {}
  const mocks = { MarketExamples, useText: () => en => en, useOps: () => ops, signalUpdates,
    publishedStrategy: () => false, serverTrial: () => false };
  const { HomeSignals } = component("overview/home-signals.tsx", mocks);
  const { HomeStrategies } = component("overview/home-strategies.tsx", mocks);
  for (const section of [HomeSignals({}), HomeStrategies({ trials: [] })])
    assert.equal(section.props.children[1].type, MarketExamples);
});
