import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import * as jsx from "react/jsx-runtime";
import ts from "typescript";

// Render only TradingAccounts' immediate children. This exercises the keys React
// uses to reconcile the controls and the balance panel as operations refresh.
test("account controls keep one distinct identity across polls and reset on rebind", () => {
  const file = new URL("../../components/accounts/accounts.tsx", import.meta.url);
  const { outputText } = ts.transpileModule(readFileSync(file, "utf8"), {
    fileName: "accounts.tsx",
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  });
  const exports = {};
  const ops = { enabled: true, loading: false, account: { key: "binding-a" } };
  const hooks = {
    useOps: () => ops,
    useText: () => (english) => english,
    AccountControls: "controls",
    TestnetPanel: "balance",
  };
  runInNewContext(outputText, { exports, require: (id) => (id === "react/jsx-runtime" ? jsx : hooks) });
  const render = () => exports.TradingAccounts({}).props.children.filter(Boolean);
  const controls = () => render().find((child) => child.type === "controls");
  const first = controls().key;
  assert.ok(first);
  assert.equal(render().filter((child) => child.key === first).length, 1);
  ops.offline = true;
  assert.equal(controls(), undefined);
  ops.offline = false;
  ops.account = { key: "binding-a" };
  assert.equal(controls().key, first);
  ops.account = { key: "binding-b" };
  assert.notEqual(controls().key, first);
});
