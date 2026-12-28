import { marketSources } from "../../lib/api/sources";
import { useText } from "./language";

export function ResearchSources({ sources }: { sources?: string[] }) {
  const tr = useText();
  const labels = marketSources(sources);
  if (!labels) return null;
  return (
    <small className="research-sources">
      {tr("Market sources", "市场来源")} · {labels.map(label => label
        .replace("completed daily bars", tr("completed daily bars", "已收盘日线"))
        .replace("GLOBAL_QUOTE close", tr("GLOBAL_QUOTE close", "GLOBAL_QUOTE 收盘价"))
      ).join(" / ")}
    </small>
  );
}
