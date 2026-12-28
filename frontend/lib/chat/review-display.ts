import type { Turn } from "./sessions";
import type { OpLink, WorkItem } from "../api/operations";

// Keep the original history for subsequent requests. The card shows the decision.
export function visibleQuestion(turn: Turn) {
  return turn.decision ? "" : turn.question;
}

const prompts = [
  "Review the request in the dialog · 请在弹窗中核对后确认",
  "Review the card in this message, then choose Approve or Decline.",
  "请核对这条消息中的卡片，再选择「批准」或「拒绝」。",
];

export function reviewAnswer(turn: Turn) {
  if (!turn.approval) return turn.answer;
  const text = turn.answer.trimEnd();
  const prompt = prompts.find((p) => text.endsWith(p));
  return prompt ? text.slice(0, -prompt.length).trimEnd() : turn.answer;
}

// Older servers echoed the original link in the decision response.
export function repeatedReview(turns: Turn[], index: number, link: OpLink) {
  const previous = turns[index - 1];
  const approval = previous?.approval;
  return !!(
    approval?.decided &&
    approval.decided === turns[index].decision &&
    approval.kind === link.kind &&
    approval.id === link.id &&
    !link.operation &&
    (previous.tools ?? (previous.tool ? [previous.tool] : [])).some(
      (other) => other.id === link.id && other.kind === link.kind && !other.operation,
    )
  );
}

// Historical alert evidence has no side. Show it only when the workspace
// still identifies that exact record as a price notification.
export function visibleRecords(
  records: NonNullable<Turn["records"]>,
  items: WorkItem[],
  researchOnly: boolean,
) {
  if (!researchOnly) return records;
  return records.filter(({ kind, id }) => {
    if (kind === "trade" || kind === "strategy") return false;
    if (kind !== "alert") return true;
    return items.some(
      (item) => item.kind === "alert" && item.id === id && !item.spec.side && !item.execution,
    );
  });
}

// Keep the failed attempt in history without showing two copies of the
// question when the user reconnects and resends it immediately.
export function resentQuestion(turns: Turn[], index: number) {
  const turn = turns[index], next = turns[index + 1];
  return !!(turn.workspaceLost && turn.error && turn.retryable && !turn.approval &&
    !turn.decision && next && !next.decision && !next.ideaResult && !next.trialResult &&
    turn.question && turn.question === next.question);
}
