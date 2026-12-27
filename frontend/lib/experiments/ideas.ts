import type { WorkItem } from "../api/operations";

export function ideaQuestion(item: WorkItem) {
  return item.question?.trim() || item.spec.hypothesis?.trim() || item.spec.title?.trim() || "";
}

export function matchingIdeas(items: WorkItem[], query: string) {
  const term = query.trim().toLowerCase();
  return items.filter(
    (i) =>
      i.kind === "idea" &&
      i.state !== "draft" &&
      i.state !== "deleted" &&
      [
        ideaQuestion(i),
        i.spec.title,
        i.spec.hypothesis,
        i.spec.symbols?.join(" "),
        i.result.summary,
        i.result.verdict,
        i.error,
      ]
        .join(" ")
        .toLowerCase()
        .includes(term),
  );
}
