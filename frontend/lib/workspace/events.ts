import type { Item } from "../local/demo";
import type { Studio } from "../local/studio";

// The browser keeps only the newest local events. Server activity has its own history.
export const MAX_EVENTS = 300;
export function capEvents<T extends Pick<Studio, "events">>(data: T): T {
  return data.events.length > MAX_EVENTS
    ? { ...data, events: data.events.slice(0, MAX_EVENTS) }
    : data;
}

// Built-in fixtures use relative labels such as "2m ago". Nothing a user does creates one.
const relative = /^\d+[mh] ago$/;

// Runs once on load. Older stores used one inbox-wide read flag and unmarked fixtures.
export function migrateEvents(events: Item[], read = false): Item[] {
  return events.slice(0, MAX_EVENTS).map((e) => ({
    ...e,
    seen: e.seen ?? read,
    ...((e.sample ?? relative.test(e.time)) ? { sample: true } : {}),
  }));
}

// A new local event, stamped in ISO time so it renders in the reader's time zone.
export function localEvent(fields: Omit<Item, "id" | "time" | "seen">): Item {
  return { ...fields, id: crypto.randomUUID(), time: new Date().toISOString(), seen: true };
}

const iso = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/;
export const isoTime = (time: string) => iso.test(time);

// Older events store a display label such as "Dec 27, 3:04 PM HKT" or "2m ago". Those
// are translated as text; ISO stamps are formatted for the reader's locale and zone.
export function eventTime(
  time: string,
  tr: (en: string) => string,
  language: string,
  clock = false,
) {
  if (!isoTime(time))
    return clock ? (time.match(/(\d{1,2}:\d{2}(?: [AP]M)?)/)?.[1] ?? tr(time)) : tr(time);
  const date = new Date(time),
    locale = language === "zh-CN" ? "zh-CN" : "en-US";
  return clock
    ? date.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleString(locale, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
}
