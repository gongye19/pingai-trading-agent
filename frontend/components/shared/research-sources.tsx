import { marketLabel, marketSources } from "../../lib/api/sources";
import { useText } from "./language";

export function ResearchSources({ sources }: { sources?: string[] }) {
  const tr = useText();
  const labels = marketSources(sources);
  if (!labels) return null;
  return (
    <small className="research-sources">
      {tr("Market sources", "市场来源")} · {labels.map(label => marketLabel(label, tr)).join(" / ")}
    </small>
  );
}
