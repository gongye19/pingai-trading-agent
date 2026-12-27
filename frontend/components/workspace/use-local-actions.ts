import { id, interpret, marketOf, now, type Item, type Market, type Note } from "../../lib/local/demo";
import { localEvent } from "../../lib/workspace/events";
import { attachment, forgetSource, removeNote } from "../../lib/knowledge/notebook";
import { research } from "../../lib/api/research";
import { type Studio, type Trial } from "../../lib/local/studio";
import { useText } from "../shared/language";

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

export async function cancelTrial(t: Trial) {
  if (t.remote) await research("runs/" + t.id, "DELETE");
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
