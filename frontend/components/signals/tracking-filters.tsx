import { ChevronDown, CirclePlus, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { WorkItem } from "../../lib/api/operations";
import type { TrackingSelection } from "../../lib/signals/tracking-filters";
import { workStates } from "../operations/operations";
import { useText } from "../shared/language";
import "./tracking-filters.css";

function FieldFilter({
  label,
  values,
  options,
  name,
  change,
}: {
  label: string;
  values: string[];
  options: string[];
  name: (value: string) => string;
  change: (values: string[]) => void;
}) {
  const [open, show] = useState(false);
  const id = useId();
  const area = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    function outside(event: Event) {
      if (!area.current?.contains(event.target as Node)) show(false);
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);
  const active = values.length > 0;
  return (
    <div
      className="track-filter"
      ref={area}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          show(false);
          button.current?.focus();
        }
      }}
    >
      <button
        type="button"
        ref={button}
        data-active={active}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        disabled={!options.length && !active}
        onClick={() => show(!open)}
      >
        {!active && <CirclePlus size={14} aria-hidden />}
        {label}
        {active && <span>{values.length === 1 ? name(values[0]) : values.length}</span>}
        <ChevronDown size={13} aria-hidden />
      </button>
      {open && (
        <div role="group" id={id} aria-label={label}>
          {Array.from(new Set([...options, ...values])).map((value) => (
            <label key={value}>
              <input
                type="checkbox"
                checked={values.includes(value)}
                onChange={(e) =>
                  change(e.target.checked ? [...values, value] : values.filter((v) => v !== value))
                }
              />
              {name(value)}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

export function TrackingFilters({
  records,
  count,
  filters,
  change,
  clear,
  filtered,
  loading,
}: {
  records: WorkItem[];
  count: number;
  filters: TrackingSelection;
  change: (value: TrackingSelection) => void;
  clear: () => void;
  filtered: boolean;
  loading: boolean;
}) {
  const tr = useText();
  const symbols = Array.from(
    new Set(records.flatMap((r) => (r.spec.symbol ? [r.spec.symbol] : []))),
  ).sort();
  return (
    <div className="track-filters" role="group" aria-label={tr("Tracking filters", "跟踪筛选")}>
      <FieldFilter
        label={tr("Symbol", "标的")}
        values={filters.symbol}
        options={symbols}
        name={(v) => v}
        change={(symbol) => change({ ...filters, symbol })}
      />
      <FieldFilter
        label={tr("Side", "买卖方向")}
        values={filters.side}
        options={["buy", "sell"]}
        name={(v) => (v === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出"))}
        change={(side) => change({ ...filters, side })}
      />
      <FieldFilter
        label={tr("Status", "状态")}
        values={filters.state}
        options={records.map((r) => r.state)}
        name={(v) =>
          v === "active" ? tr("Running", "运行中") : workStates[v] ? tr(...workStates[v]) : v
        }
        change={(state) => change({ ...filters, state })}
      />
      {!loading && (
        <span role="status">
          {tr(count + " of " + records.length, count + " / " + records.length + " 条")}
        </span>
      )}
      {filtered && (
        <button type="button" className="subtle" onClick={clear}>
          <X size={14} aria-hidden />
          {tr("Clear all", "清空筛选")}
        </button>
      )}
    </div>
  );
}
