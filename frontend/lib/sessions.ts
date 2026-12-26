import type { Asset, Item, Market, Data } from "./demo";

export type Scope =
  | { entry: "workspace" }
  | { entry: "market"; markets: Market[] }
  | { entry: "strategy"; strategy: string }
  | { entry: "notebook"; note: string; excerpt?: string };

export type Turn = {
  tool?: import("./operations").OpLink;
  toolRead?: boolean;
  recall?: { id: string; version: number; kind: string }[];
  suggestion?: { body: string; kind: "preference" | "lesson" | "thesis"; id?: string };
  model?: string;
  pending?: string;
  error?: boolean;
  proposal?: import("./research").Proposal;
  question: string;
  answer: string;
  symbol?: Asset;
  evidence: string;
};
export type Session = {
  pinned?: boolean;
  id: string;
  title: string;
  scope: Scope;
  turns: Turn[];
};

export function appendTurn(session: Session, turn: Turn): Session {
  return {
    ...session,
    title: session.title || turn.question.slice(0, 64),
    turns: [...session.turns, turn],
  };
}

// Only the initial migration consults the old inbox-wide flag.
export function migrateEvents(events: Item[], read: boolean): Item[] {
  return events.map((event) => ({ ...event, seen: event.seen ?? read }));
}

// Chat entry points get only the strategy facts they are allowed to use.
// A notebook handoff already contains the selected text as its first turn.
export function sessionFacts(scope: Scope, data: Data): Pick<Data, "strategies" | "events"> {
  if (scope.entry === "market" || scope.entry === "notebook") return { strategies: [], events: [] };
  const strategies =
    scope.entry === "strategy"
      ? data.strategies.filter((s) => s.id === scope.strategy)
      : data.strategies;
  const ids = new Set(strategies.map((s) => s.id));
  return { strategies, events: data.events.filter((e) => e.strategy && ids.has(e.strategy)) };
}

// Keep the original last-message order inside each group, including older local sessions.
export type ChatSummary = Pick<Session, "id" | "title" | "pinned"> & {
  turns: Pick<Turn, "question" | "answer">[];
};
export function sessionGroups<T extends ChatSummary>(sessions: T[], query: string) {
  const term = query.trim().toLowerCase();
  const match = (value: string) => value.toLowerCase().includes(term);
  const visible = sessions.filter(
    (s) => !term || match(s.title) || s.turns.some((t) => match(t.question) || match(t.answer)),
  );
  return { pinned: visible.filter((s) => s.pinned), recent: visible.filter((s) => !s.pinned) };
}
