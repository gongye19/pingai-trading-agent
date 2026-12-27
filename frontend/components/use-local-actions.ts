import { assets, id, interpret, marketOf, money, now, type Item, type Market, type Note } from "../lib/demo";
import { demoFill } from "../lib/accounts";
import { localEvent, migrateEvents } from "../lib/events";
import { serverPart, withServer } from "../lib/ownership";
import { attachment, forgetSource, removeNote } from "../lib/notebook";
import { research } from "../lib/research";
import { changeRun, trialTitle, type Paper, type Studio, type Trial } from "../lib/studio";
import { useText } from "./language";

export type Save = (
  values: Partial<Studio> | ((prev: Studio) => Partial<Studio>),
  kind: Item["kind"],
  title: string,
  detail: string,
  strategy?: string,
  scope?: Market,
) => void;

type Context = {
  data: Studio;
  write: (update: (prev: Studio) => Studio) => void;
  save: Save;
  go: (to: string) => void;
  view: string;
  notify: (message: string) => void;
};

export function textMarket(text: string) {
  const symbol = interpret(text).asset;
  return symbol ? marketOf(symbol) : undefined;
}

// Local demo experiments and paper strategies. Server runs are cancelled through the API.
export function useTrialActions({
  data,
  write,
  save,
  go,
  view,
  notify,
  route,
  setRoute,
  started,
  published,
}: Context & {
  route: string;
  setRoute: (route: string) => void;
  started: () => void;
  published: () => void;
}) {
  const tr = useText();
  const orders = data.paperOrders ?? [];
  function startRun(t: Trial) {
    if (!t.rule) return;
    const next: Trial = {
      ...t,
      id: t.id && t.state === "Draft" ? t.id : id(),
      state: "Running",
      started: Date.now(),
      date: now(),
      result: undefined,
      recent: undefined,
    };
    write((prev) => changeRun(prev, next, next.date));
    started();
    if (view !== "ai") go("experiment/" + next.id);
  }
  function stopRun(t: Trial) {
    if (t.remote) {
      void research("runs/" + t.id, "DELETE").catch(() =>
        notify(tr("Could not cancel. Try again.", "取消失败，请重试。")),
      );
      return;
    }
    const stamp = now();
    write((prev) => changeRun(prev, { ...t, state: "Cancelled", date: stamp }, stamp));
  }
  // The experiment wizard saved a draft or finished a run.
  function recordTrial(t: Trial) {
    write((prev) => ({
      ...prev,
      trials: [t, ...prev.trials.filter((x) => x.id !== t.id)],
      events: [
        localEvent({
          actor: "user",
          title: "Experiment · " + t.state,
          market: t.rule ? marketOf(t.rule.symbol) : textMarket(t.idea),
          kind: "update",
          detail: trialTitle(t) + " · " + t.idea,
        }),
        ...prev.events,
      ],
    }));
    if (t.state === "Completed" && "experiment/" + t.id !== route) {
      const next = "experiment/" + t.id;
      history.replaceState(null, "", "#" + next);
      setRoute(next);
    }
    if (t.state !== "Completed") notify("Experiment · " + t.state);
  }
  function publishPaper(s: Paper) {
    if (data.strategies.some((p) => p.trialId === s.trialId)) return;
    save(
      { strategies: [s, ...data.strategies] },
      "update",
      "Paper strategy published",
      s.name + " · " + money(s.capital!) + " · " + money(s.amount),
      s.id,
    );
    published();
    if (view !== "ai") go("strategies");
  }
  function previewFill(s: Paper) {
    if (
      !s.active ||
      s.archived ||
      !s.trialId ||
      s.amount > (s.capital ?? 0) ||
      orders.some((o) => o.strategy === s.id)
    )
      return;
    const time = new Intl.DateTimeFormat("en-US", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      timeZone: "Asia/Hong_Kong",
    })
      .format(new Date())
      .replace(",", "");
    const order = demoFill(s, assets[s.symbol].price, time);
    save(
      {
        paperOrders: [order, ...orders],
        strategies: data.strategies.map((p) => (p.id === s.id ? { ...p, pnl: 0 } : p)),
      },
      "trade",
      tr("Sample fill recorded", "已记录示例成交"),
      order.id + " · " + money(s.amount),
      s.id,
    );
  }
  return { startRun, stopRun, recordTrial, publishPaper, previewFill };
}

// Browser notebook: notes, edits and deletes (with their stored attachments).
export function useNoteActions({ write, save, go, view, notify }: Omit<Context, "data">) {
  const tr = useText();
  function saveNote(text: string, title?: string) {
    const item = { id: id(), text, title, date: now() };
    save(
      (prev) => ({ notes: [item, ...prev.notes] }),
      "note",
      "Note saved",
      "Saved in this browser’s notebook. No trading rules changed.",
      undefined,
      textMarket(text),
    );
    if (view === "notebook") go("notebook/" + item.id);
  }
  function updateNote(item: Note, label?: string) {
    write((prev) => {
      const notes = prev.notes.some((x) => x.id === item.id)
        ? prev.notes.map((x) => (x.id === item.id ? item : x))
        : [item, ...prev.notes];
      if (!label) return { ...prev, notes };
      const entry = localEvent({
        kind: "note",
        title: label,
        detail: tr("Notebook updated locally.", "笔记已在本地更新。"),
        area: "Notebook",
        actor: "user",
      });
      return { ...prev, notes, events: [entry, ...prev.events] };
    });
  }
  async function deleteNote(n: Note) {
    if (n.file)
      try {
        await attachment(n.id, null);
      } catch {
        notify(tr("Could not delete attachment.", "无法删除附件。"));
        return;
      }
    // The attachment delete awaited above; apply to the latest notes, not this render's.
    save(
      (prev) => ({
        notes: removeNote(prev.notes, n.id),
        notebookChats: forgetSource(prev.notebookChats, n.id),
      }),
      "note",
      "Note deleted",
      "Removed a local notebook entry.",
    );
    go("notebook");
  }
  return { saveNote, updateNote, deleteNote };
}

// Reset demo records. Signed-in chats and server experiments are not demo data and stay.
export function useReset({
  data,
  write,
  go,
  notify,
  example,
  keepServer,
  done,
}: Pick<Context, "data" | "write" | "go" | "notify"> & {
  example: Studio;
  keepServer: boolean;
  done: () => void;
}) {
  const tr = useText();
  return async function reset() {
    try {
      await Promise.all(data.notes.filter((n) => n.file).map((n) => attachment(n.id, null)));
    } catch {
      notify(tr("Could not clear attachments.", "无法清除附件。"));
      return;
    }
    write((prev) => ({
      ...(keepServer ? withServer(example, serverPart(prev)) : example),
      events: [
        localEvent({
          title: tr("Demo restored"),
          kind: "update",
          detail: tr("Demo restored"),
          actor: "user",
        }),
        ...migrateEvents(example.events),
      ],
    }));
    done();
    go("overview");
    notify("Demo restored");
  };
}
