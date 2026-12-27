import { useText } from "../shared/language";

export function NotebookBadge() {
  const tr = useText();
  return <span className="notebook-badge">{tr("In development", "开发中")}</span>;
}
