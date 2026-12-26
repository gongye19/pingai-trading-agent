import type { Command, Page } from "./commands";
import type { Studio } from "./studio";

type Text = (en: string, zh?: string) => string;

export async function drive(
  command: Command,
  data: Studio,
  signal: AbortSignal,
  tr: Text,
  dispatch: (action: () => void) => void,
  progress: (s: string) => void,
) {
  const wait = async (ms: number) => {
    await new Promise((r) => setTimeout(r, ms));
    signal.throwIfAborted();
  };
  const blocked = tr("The page changed. Check it and try again.", "页面已变化，请核对后重试。");
  async function find(selector: string) {
    for (let i = 0; i < 24; i++) {
      signal.throwIfAborted();
      const element = document.querySelector<HTMLElement>(selector);
      if (element && !element.matches(":disabled")) return element;
      await wait(50);
    }
    throw Error(blocked);
  }
  async function act(selector: string, label: string, value?: string, guard?: () => boolean) {
    progress(label);
    const el = await find(selector);
    const dialog = document.querySelector("dialog[open]");
    if (dialog && !dialog.contains(el)) throw Error(blocked);
    const highlight = el.closest<HTMLElement>(".symbol-picker,.preference-row") ?? el;
    highlight.scrollIntoView({ block: "nearest" });
    highlight.classList.add("operating");
    try {
      await wait(450);
      if (
        (guard && !guard()) ||
        !el.isConnected ||
        document.querySelector(selector) !== el ||
        document.querySelector("dialog[open]") !== dialog ||
        el.matches(":disabled")
      )
        throw Error(blocked);
      if (value === undefined) dispatch(() => el.click());
      else if (el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement) {
        if (el instanceof HTMLTextAreaElement && el.value && el.value !== value)
          throw Error(tr("Keep or clear your unsent draft first.", "请先保存或清除未发送的草稿。"));
        const proto =
          el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLTextAreaElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, value);
        dispatch(() =>
          el.dispatchEvent(
            new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }),
          ),
        );
        if (el.value !== value) throw Error(blocked);
      }
    } finally {
      highlight.classList.remove("operating");
    }
    await wait(130);
  }
  async function page(key: Page) {
    if (
      document.querySelector("main")?.dataset.view !== key &&
      Array.from(
        document.querySelectorAll<HTMLTextAreaElement>("main textarea:not([data-saved-editor])"),
      ).some((el) => el.value.trim())
    )
      throw Error(tr("Keep or clear your unsent draft first.", "请先保存或清除未发送的草稿。"));
    if (key === "experiments") {
      if (!document.querySelector('[data-tab="experiments"]')) await page("strategies");
      await act('[data-tab="experiments"]', tr("Opening experiments", "打开实验"));
      await find('main[data-view="experiments"]');
      return;
    }
    const selector = '[data-page="' + key + '"]';
    const link = await find(selector);
    await act(
      selector,
      tr("Opening ", "正在打开 ") + (link.firstChild?.nextSibling?.textContent ?? key),
    );
    await find('main[data-view="' + key + '"]');
  }
  const review = tr("Ready for your review. Nothing was submitted.", "请在页面核对并确认，尚未提交。");
  if (document.querySelector("dialog[open]"))
    throw Error(tr("Finish or close the open form first.", "请先完成或关闭当前表单。"));
  if (command.kind !== "profile" && document.querySelector(".settings-page")) {
    if (document.querySelector(".setting-card footer button:enabled"))
      throw Error(tr("Save your changes or leave settings first.", "请先保存更改或退出设置。"));
    await act(".settings-back", tr("Leaving settings", "返回工作区"));
    await find("main:not([hidden])");
  }
  switch (command.kind) {
    case "navigate":
      await page(command.page);
      break;
    case "profile": {
      if (!document.querySelector(".user-pop"))
        await act(".account-trigger", tr("Opening account", "打开账户菜单"));
      const field = command.field;
      if (field === "settings") await act('[data-user="settings"]', tr("Opening settings", "打开设置"));
      else await act('[data-user="profile"]', tr("Opening profile", "打开个人资料"));
      if (field && field !== "settings") {
        if (field === "en" || field === "zh-CN")
          await act(".language-field select", tr("Selecting language", "选择语言"), field);
        else
          await act(
            'input[name="interest"][value="' + field + '"]',
            tr("Selecting markets", "选择关注市场"),
          );
        return review;
      }
      break;
    }
    case "experiments":
    case "signals": {
      await page(command.kind);
      const signal = command.kind === "signals";
      await act(
        '[data-create="' + command.kind + '"]',
        signal ? tr("New signal", "新建信号") : tr("New experiment", "新建实验"),
      );
      const selector = 'textarea[data-idea="' + command.kind + '"]';
      await act(selector, tr("Entering your idea", "填写想法"), command.body);
      await act(
        signal ? "dialog[open] form .primary" : "[data-clarify]",
        signal ? tr("Signal preview", "信号预览") : tr("Experiment preview", "实验预览"),
        undefined,
        () => document.querySelector<HTMLTextAreaElement>(selector)?.value === command.body,
      );
      await find(command.kind === "experiments" ? ".experiment-page" : "dialog[open]");
      return review;
    }
    case "note": {
      await page("notebook");
      if (document.querySelector(".book-switch") && !document.querySelector("[data-new-note]"))
        await act(".book-switch button:first-child", tr("Opening sources", "打开来源"));
      await act("[data-new-note]", tr("Creating note", "新建笔记"));
      await act('dialog textarea[name="body"]', tr("Writing note", "填写笔记"), command.body);
      await act(
        "dialog form .actions .primary",
        tr("Saving note", "保存笔记"),
        undefined,
        () =>
          document.querySelector<HTMLTextAreaElement>('dialog textarea[name="body"]')?.value ===
          command.body,
      );
      if (document.querySelector<HTMLTextAreaElement>(".note-text")?.value !== command.body)
        throw Error(blocked);
      break;
    }
    case "experiment": {
      await page("experiments");
      const matches = data.trials.filter(
        (t) => !t.archived && t.state === "Completed" && t.rule?.symbol === command.symbol,
      );
      if (matches.length !== 1)
        throw Error(tr("Choose an experiment in the list.", "请在列表中选择具体实验。"));
      await act(
        '[data-experiment="' + CSS.escape(matches[0].id) + '"]',
        tr("Opening experiment ", "打开实验 ") + command.symbol,
      );
      await find(".experiment-page .trade-chart");
      break;
    }
    case "strategy": {
      const matches = data.strategies.filter((s) => !s.archived && s.symbol === command.symbol);
      await page("strategies");
      if (matches.length !== 1)
        throw Error(tr("Pick a strategy on the board to continue.", "请在看板上选择具体策略。"));
      const strategy = matches[0];
      await act(
        '[data-strategy="' + CSS.escape(strategy.id) + '"]',
        tr("Opening strategy ", "打开策略 ") + strategy.name,
      );
      await find('main[data-view="detail"]');
      if (command.active !== undefined) {
        if (command.active === strategy.active)
          return tr("Already in that state.", "策略已经处于该状态。");
        await act(
          '[data-toggle-strategy="' + CSS.escape(strategy.id) + '"]',
          tr("Opening confirmation", "打开确认窗口"),
        );
        await find("dialog[open]");
        return review;
      }
      break;
    }
    case "watch":
    case "chart": {
      const symbol = command.symbol;
      await page("overview");
      if (command.kind === "watch") {
        if (data.watch.includes(symbol) === command.follow)
          return tr("Watchlist already matches.", "自选已经符合要求。");
        await act("[data-edit-watch]", tr("Editing watchlist", "编辑自选"));
        await act(
          '[data-watch="' + symbol + '"][aria-pressed="' + !command.follow + '"]',
          tr("Updating ", "更新 ") + symbol,
        );
        await find('[data-watch="' + symbol + '"][aria-pressed="' + command.follow + '"]');
        await act(
          "[data-watch-done]",
          (command.follow ? tr("Added ", "加入自选 ") : tr("Removed ", "移出自选 ")) + symbol,
        );
      } else {
        if (!data.watch.includes(symbol))
          throw Error(
            tr("Add " + symbol + " to your watchlist first.", "请先把 " + symbol + " 加入自选。"),
          );
        await act(".symbol-picker select", tr("Selecting ", "选择 ") + symbol, symbol);
        if (command.range)
          await act(
            '.quotes [data-range="' + command.range + '"]',
            tr("Chart ", "行情 ") + symbol + " · " + command.range,
          );
      }
      break;
    }
  }
  return tr("Done", "已完成");
}
