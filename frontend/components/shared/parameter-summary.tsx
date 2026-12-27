import { useState, type ReactNode } from "react";
import { Pencil } from "lucide-react";
import { useText } from "./language";
import "./parameter-summary.css";

// The summary and its inputs share one value. Invalid edits stay visible.
export function ParameterSummary({
  rows,
  label,
  invalid,
  disabled,
  children,
}: {
  rows: [string, string][];
  label: string;
  invalid: boolean;
  disabled?: boolean;
  children: ReactNode;
}) {
  const tr = useText();
  const [editing, setEditing] = useState(invalid);
  const open = editing || invalid;
  return (
    <div className="parameter-summary">
      <div className="parameter-bar">
        <span>{label}</span>
        <button
          type="button"
          aria-expanded={open}
          disabled={disabled || invalid}
          onClick={() => setEditing(!open)}
        >
          {!open && <Pencil size={13} aria-hidden />}
          {open ? tr("Done", "完成") : tr("Edit", "修改")}
        </button>
      </div>
      {open ? (
        children
      ) : (
        <dl>
          {rows.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
