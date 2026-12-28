import type { RunReport } from "../api/research";
import type { Studio, Trial } from "../local/studio";

// The account snapshot omits report bodies; the server keeps one copy per run.
export function withoutReports(trials: Trial[]) {
  return trials.filter((t) => t.remote).map(({ result, recent, reportData, ...t }) => t);
}
export function restoreReport(data: Studio, id: string, r: RunReport) {
  if (r.status !== "Completed" || !r.result) return data;
  let changed = false;
  const trials = data.trials.map((t) => {
    if (t.id !== id || !t.remote || t.result) return t;
    changed = true;
    return { ...t, result: r.result, recent: r.recent ?? undefined, snapshot: r.snapshot, reportData: r.data };
  });
  return changed ? { ...data, trials } : data;
}
