import type { Deployment, Paper, Studio, Trial } from "./studio";

export const lanes = ["experiment", "paper", "live", "archived"] as const;
export type Lane = (typeof lanes)[number];
export type Card =
  | { kind: "experiment"; value: Trial }
  | { kind: "paper"; value: Paper }
  | { kind: "live"; value: Deployment };

export function cardId(card: Card) {
  return (
    card.kind +
    ":" +
    (card.kind === "live" ? (card.value.previewId ?? card.value.paperId) : card.value.id)
  );
}
export function boardCards(data: Studio): Card[] {
  const published = new Set(data.strategies.map((s) => s.trialId));
  return [
    ...data.trials
      .filter((t) => !published.has(t.id))
      .map((value) => ({ kind: "experiment" as const, value })),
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
  if (card.kind === "experiment") {
    if (to === "live") return "paperFirst";
    if (card.value.remote) return "research";
    return card.value.state === "Completed" && card.value.rule ? "publish" : "finish";
  }
  if (card.kind === "live") return to === "paper" ? "returnPaper" : "paperFirst";
  const existing = data.deployments.some((d) => d.paperId === card.value.id && !d.archived);
  if (existing) return "liveExists";
  if (to === "experiment") return "revise";
  if (stock) return "unsupported";
  return card.value.active ? "review" : "paused";
}

export function setArchived(data: Studio, card: Card, archived: boolean): Partial<Studio> {
  switch (card.kind) {
    case "experiment":
      return { trials: data.trials.map((t) => (t.id === card.value.id ? { ...t, archived } : t)) };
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

// Older drafts targeted Testnet. Never promote them to Mainnet on restore.
export function restoreDrafts(records: Deployment[] = []): Deployment[] {
  return records.map((d) =>
    d.target === "mainnet" ? { ...d, active: false } : { ...d, archived: true, active: false },
  );
}
