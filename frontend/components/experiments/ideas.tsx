import { MarketExamples } from "../shared/market-examples";
import { useState } from "react";
import { ideaQuestion, matchingIdeas } from "../../lib/experiments/ideas";
import "./experiment-library.css";
import { ResearchSources } from "../shared/research-sources";
import { CheckTime } from "../signals/monitor-meta";
import { useText } from "../shared/language";
import { useOps, verdicts, workStates } from "../operations/operations";
import { Sheet } from "../workspace/panels";
import type { WorkItem, Finding } from "../../lib/api/operations";

function IdeaRow({ item, open }: { item: WorkItem; open: () => void }) {
  const { result: r } = item,
    status = useIdeaStatus(item);
  return (
    <tr onClick={open}>
      <th scope="row">
        <button type="button" id={"work-" + item.id} aria-haspopup="dialog">
          {ideaQuestion(item) || "—"}
        </button>
      </th>
      <td>
        <span className="status" data-verdict={r.verdict} data-state={item.state}>
          {status}
        </span>
        {(r.summary || item.error) && (
          <span className="idea-summary">{r.summary || item.error}</span>
        )}
      </td>
      <td>
        <CheckTime time={item.updated ?? item.created} />
      </td>
    </tr>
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
        {item.question?.trim() && (
          <>
            <strong>{tr("Original question", "原问题")}</strong>
            <p>{item.question}</p>
          </>
        )}
        {(!item.question?.trim() ||
          (s.hypothesis && s.hypothesis.trim() !== item.question.trim())) && (
          <>
            <strong>{tr("Hypothesis", "假设")}</strong>
            <p>{s.hypothesis || s.title}</p>
          </>
        )}
        <strong>
          {tr("Result", "结果")} · {status}
          {s.days && " · " + s.days + tr(" days", " 天")}
        </strong>
        {!!s.symbols?.length && <small>{s.symbols.join(" · ")}</small>}
        <FindingSummary report={r} />
        {item.state === "completed" && s.days !== 30 && r.recent && (
          <div className="idea-comparison">
            <div className="line">
              <strong>{tr("Last 30 days", "近 30 天对照")}</strong>
              {r.recent.verdict && <small>{tr(...verdicts[r.recent.verdict])}</small>}
            </div>
            <FindingSummary report={r.recent} />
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
      <ResearchSources sources={report.sources} />
    </>
  );
}

export function IdeaList({ query = "", focus }: { query?: string; focus?: string }) {
  const { items, enabled, offline, loading, refresh, researchOnly } = useOps(),
    tr = useText();
  const [selected, select] = useState(focus);
  const ideas = matchingIdeas(items, query);
  const current = ideas.find((item) => "work-" + item.id === selected);
  if (loading) return <p role="status">{tr("Loading…", "正在加载…")}</p>;
  if (!enabled) return <p className="hint">{tr("Workspace offline", "工作区离线")}</p>;
  if (researchOnly && !offline && !matchingIdeas(items, "").length)
    return <MarketExamples kind="ideas" query={query} />;
  return (
    <section className="idea-list" aria-label={tr("Ideas", "想法")}>
      {offline && (
        <p role="alert">
          {tr("Sync interrupted. Data may be stale.", "同步中断，数据可能已过期。")}{" "}
          <button className="subtle" onClick={() => void refresh()}>
            {tr("Retry", "重试")}
          </button>
        </p>
      )}
      {ideas.length ? (
        <table className="idea-table">
          <thead>
            <tr>
              {[tr("Idea", "想法"), tr("Result", "结果"), tr("Time", "时间")].map((label) => (
                <th key={label} scope="col">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ideas.map((item) => (
              <IdeaRow key={item.id} item={item} open={() => select("work-" + item.id)} />
            ))}
          </tbody>
        </table>
      ) : (
        !offline && (
          <p className="empty">
            {query
              ? tr("No matches", "没有匹配的记录")
              : tr("Ask PingAI to check an idea.", "在对话中让 PingAI 验证想法。")}
          </p>
        )
      )}
      {current && <IdeaDetail item={current} close={() => select(undefined)} />}
    </section>
  );
}
