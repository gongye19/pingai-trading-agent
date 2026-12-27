import type { Note } from "../local/demo";
import type { Studio } from "../local/studio";

export function heading(n: Note) {
  return (
    n.title?.trim() ||
    n.text
      .trim()
      .split(/[\n。？！?]/)[0]
      .slice(0, 64) ||
    n.file?.name ||
    n.url ||
    ""
  );
}
export function webLink(value: string) {
  try {
    const url = new URL(value);
    if (["https:", "http:"].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch {}
}
function linkedNotes(n: Note, notes: Note[]) {
  const titles = Array.from(n.text.matchAll(/\[\[([^\]\n]+)\]\]/g), (m) => m[1].trim().toLowerCase());
  return notes.filter(
    (x) => x.id !== n.id && (n.links?.includes(x.id) || titles.includes(heading(x).toLowerCase())),
  );
}
export function references(n: Note, data: Studio) {
  const trials = data.trials.filter((t) => t.noteId === n.id);
  return {
    outgoing: linkedNotes(n, data.notes),
    incoming: data.notes.filter((x) => linkedNotes(x, [n]).length > 0),
    jobs: data.jobs.filter((j) => j.noteId === n.id),
    trials,
    papers: data.strategies.filter((s) => trials.some((t) => t.id === s.trialId)),
    chats: (data.sessions ?? []).filter((s) => s.scope.entry === "notebook" && s.scope.note === n.id),
  };
}
export function removeNote(notes: Note[], id: string) {
  return notes
    .filter((n) => n.id !== id)
    .map((n) => (n.links?.includes(id) ? { ...n, links: n.links.filter((i) => i !== id) } : n));
}
export function approvedContext(notes: Note[], scope: import("../chat/sessions").Scope) {
  if (scope.entry === "notebook") {
    const note = notes.find((n) => n.id === scope.note);
    return { note: note ? (scope.excerpt ?? note.text) : undefined };
  }
  if (scope.entry === "workspace")
    return { preferences: notes.flatMap((n) => (n.memory?.trim() ? [n.memory.trim()] : [])) };
  return {};
}
// Keep binary content out of the JSON workspace and out of all model inputs.
export async function attachment(id: string, file?: File | null): Promise<File | undefined> {
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const open = indexedDB.open("pingai-notebook", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("files");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => resolve(open.result);
  });
  try {
    return await new Promise<File | undefined>((resolve, reject) => {
      const tx = db.transaction("files", file === undefined ? "readonly" : "readwrite");
      const store = tx.objectStore("files");
      const req = file === null ? store.delete(id) : file ? store.put(file, id) : store.get(id);
      tx.oncomplete = () => resolve(file === undefined ? req.result : undefined);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

type Excerpt = { sourceId: string; text: string };
export type BookChat = {
  id: string;
  title: string;
  pinned?: boolean;
  sourceIds: string[];
  turns: { question: string; quotes: Excerpt[] }[];
};
export type NotebookChats = { active?: string; items: BookChat[] };

export function askNotebook(
  chats: NotebookChats,
  sources: Note[],
  prompt: string,
  newId: string,
): NotebookChats {
  const question = prompt.trim();
  if (!question || !sources.length) return chats;
  const previous = chats.items.find((item) => item.id === chats.active);
  const quotes = sources
    .map((note) => {
      const text = (note.excerpt || note.text).trim();
      return { sourceId: note.id, text: text.slice(0, 340) + (text.length > 340 ? "…" : "") };
    })
    .filter((q) => q.text);
  const chat = {
    ...previous,
    id: previous?.id ?? newId,
    title: previous?.title || question.slice(0, 64),
    sourceIds: sources.map((s) => s.id),
    turns: [...(previous?.turns ?? []), { question, quotes }],
  };
  return { active: chat.id, items: [chat, ...chats.items.filter((item) => item.id !== chat.id)] };
}

export function forgetSource(chats: NotebookChats | undefined, id: string): NotebookChats | undefined {
  if (!chats) return;
  return {
    ...chats,
    items: chats.items.map((item) => ({
      ...item,
      sourceIds: item.sourceIds.filter((key) => key !== id),
      turns: item.turns.map((turn) => ({
        ...turn,
        quotes: turn.quotes.filter((q) => q.sourceId !== id),
      })),
    })),
  };
}
