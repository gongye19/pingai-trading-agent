import { useState } from "react";
import { brief } from "../../lib/chat/sessions";
import "./experiment-library.css";
import { Lightbulb } from "lucide-react";
import { useText } from "../shared/language";
import { useOps, verdicts, workStates } from "../operations/operations";
import { Sheet } from "../workspace/panels";
import type { WorkItem, Finding } from "../../lib/api/operations";

function IdeaCard({ item }: { item: WorkItem }) {
  const tr = useText(),
    { spec: s, result: r } = item;
  const [open, show] = useState(false);
  const status = useIdeaStatus(item);
  return (
    <>
      <button
        type="button"
        className="card lab-row idea-card"
        id={"work-" + item.id}
        onClick={() => show(true)}
        aria-haspopup="dialog"
      >
        <span className="line">
          <span className="entity">
            <Lightbulb size={16} />
            <small>{s.symbols?.join(" · ") || tr("Idea", "想法")}</small>
          </span>
          {s.days && (
            <small>
              {s.days} {tr("days", "天")}
            </small>
          )}
        </span>
        <b>{s.hypothesis || s.title}</b>
        <span className="idea-outcome">
          <span className="status" data-verdict={r.verdict} data-state={item.state}>
            {status}
          </span>
          {(r.summary || item.error) && <span>{brief(r.summary || item.error || "", 90)}</span>}
        </span>
      </button>
      {open && <IdeaDetail item={item} close={() => show(false)} />}
    </>
  );
}

function useIdeaStatus(item: WorkItem) {
  const tr = useText(),
    r = item.result;
  return item.state === "active"
    ? tr("Calculating…", "计算中…")
    : r.verdict
      ? tr(...verdicts[r.verdict])
      : workStates[item.state]
        ? tr(...workStates[item.state])
        : item.state;
}

export function IdeaDetail({ item, close }: { item: WorkItem; close: () => void }) {
  const tr = useText(),
    status = useIdeaStatus(item),
    { spec: s, result: r } = item;
  return (
    <Sheet title={s.title || tr("Idea", "想法")} close={close}>
      <section className="sheet-body stack idea-result">
        <strong>{tr("Hypothesis", "假设")}</strong>
        <p>{s.hypothesis || s.title}</p>
        <strong>
          {tr("Result", "结果")} · {status}
          {s.days && " · " + s.days + tr(" days", " 天")}
        </strong>
        <FindingSummary report={r} />
        {item.state === "completed" && s.days !== 30 && (
          <div className="idea-comparison">
            <div className="line">
              <strong>{tr("Last 30 days", "近 30 天对照")}</strong>
              {r.recent?.verdict && <small>{tr(...verdicts[r.recent.verdict])}</small>}
            </div>
            {r.recent ? (
              <FindingSummary report={r.recent} />
            ) : (
              <small>
                {r.recentError
                  ? tr("30-day comparison unavailable.", "暂时无法获取近 30 天对照。")
                  : tr(
                      "No comparison saved. Request a 30-day check in chat.",
                      "此报告未保存对照。可在对话中发起 30 天验证。",
                    )}
              </small>
            )}
          </div>
        )}
        {item.error && <small role="alert">{item.error}</small>}
      </section>
    </Sheet>
  );
}

function FindingSummary({ report }: { report: Finding }) {
  return (
    <>
      {report.summary && <p>{report.summary}</p>}
      {!!report.figures?.length && (
        <div className="idea-figures">
          {report.figures.map((f, i) => (
            <span key={i}>
              <small>{f.label}</small>
              <b>{f.value}</b>
            </span>
          ))}
        </div>
      )}
      {report.period && <small>{report.period}</small>}
    </>
  );
}

export function IdeaList({ query = "" }: { query?: string }) {
  const { items, enabled } = useOps(),
    tr = useText();
  const ideas = items.filter(
    (i) =>
      i.kind === "idea" &&
      i.state !== "draft" &&
      JSON.stringify(i.spec).toLowerCase().includes(query.trim().toLowerCase()),
  );
  if (!enabled) return <p className="hint">{tr("Workspace offline", "工作区离线")}</p>;
  return (
    <section className="idea-list" aria-label={tr("Ideas", "想法")}>
      {ideas.length ? (
        <div className="experiment-cards">
          {ideas.map((i) => (
            <IdeaCard item={i} key={i.id} />
          ))}
        </div>
      ) : (
        <p className="empty">
          {tr("Ask PingAI to check an idea.", "在对话中让 PingAI 验证想法。")}
        </p>
      )}
    </section>
  );
}
