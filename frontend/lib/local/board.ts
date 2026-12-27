import type { Deployment, Paper, Studio } from "./studio";

export const lanes = ["paper", "live", "archived"] as const;
export type Lane = (typeof lanes)[number];
export type Card = { kind: "paper"; value: Paper } | { kind: "live"; value: Deployment };

export function cardId(card: Card) {
  return (
    card.kind +
    ":" +
    (card.kind === "live" ? (card.value.previewId ?? card.value.paperId) : card.value.id)
  );
}
export function boardCards(data: Studio): Card[] {
  return [
    ...data.strategies.map((value) => ({ kind: "paper" as const, value })),
    ...data.deployments.map((value) => ({ kind: "live" as const, value })),
  ];
}
export function laneOf(card: Card): Lane {
  return card.value.archived ? "archived" : card.kind;
}
export function transition(data: Studio, card: Card, to: Lane, stock: boolean) {
  if (laneOf(card) === to) return "none";
  if (card.value.archived) {
    if (card.kind === "live") return to === "paper" ? "openPaper" : "reviewAgain";
    return to === card.kind ? "restore" : "restoreFirst";
  }
  if (to === "archived") {
    if (
      card.kind === "paper" &&
      data.deployments.some((d) => d.paperId === card.value.id && !d.archived)
    )
      return "liveExists";
    return "archive";
  }
  if (card.kind === "live") return "returnPaper";
  const existing = data.deployments.some((d) => d.paperId === card.value.id && !d.archived);
  if (existing) return "liveExists";
  if (stock) return "unsupported";
  return card.value.active ? "review" : "paused";
}

export function setArchived(data: Studio, card: Card, archived: boolean): Partial<Studio> {
  switch (card.kind) {
    case "paper":
      return {
        strategies: data.strategies.map((s) =>
          s.id === card.value.id ? { ...s, archived, active: false } : s,
        ),
      };
    case "live":
      return {
        deployments: data.deployments.map((d) =>
          (d.previewId ?? d.paperId) === (card.value.previewId ?? card.value.paperId)
            ? { ...d, archived, active: false }
            : d,
        ),
      };
  }
}

// Existing browser drafts are inert. Keep older untargeted previews archived.
export function restoreDrafts(records: Deployment[] = []): Deployment[] {
  return records.map((d) =>
    d.target === "mainnet" || d.target === "local"
      ? { ...d, target: "local", active: false }
      : { ...d, archived: true, active: false },
  );
}
