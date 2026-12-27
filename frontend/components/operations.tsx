import { chatCommand } from "../lib/sessions";
import {
  reviewBlock,
  publicationRefusal,
  eligibleExperiment,
  publishedStrategy,
} from "../lib/strategy-board";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Play, Pause, RefreshCw, ExternalLink, X } from "lucide-react";
import { AlertHistory } from "./alert-history";
import { executionNotice, fillNotice, hasExecutionMode, receiptState } from "../lib/execution";
import { ApiError, research } from "../lib/research";
import {
  command,
  prepare,
  tradeLabel,
  itemName,
  type Op,
  type Ops,
  type OpLink,
  type Trade,
  type WorkItem,
  type Finding,
  type LinkItem,
} from "../lib/operations";
import type { Trial } from "../lib/studio";
import { useText } from "./language";

const empty: Ops = { items: [], trades: [], events: [], unread: 0, signing: false };
export function useOperations(enabled: boolean) {
  const [data, set] = useState(empty),
    [loading, load] = useState(enabled),
    [offline, fail] = useState(false);
  const seq = useRef(0);
  const refresh = useCallback(async () => {
    if (!enabled) return;
    const n = ++seq.current;
    try {
      const next = await research<Ops>("operations");
      if (n === seq.current) {
        set(next);
        fail(false);
      }
    } catch {
      if (n === seq.current) fail(true);
    } finally {
      if (n === seq.current) load(false);
    }
  }, [enabled]);
  useEffect(() => {
    if (!enabled) return;
    void refresh();
    const timer = setInterval(refresh, 6000);
    return () => clearInterval(timer);
  }, [enabled, refresh]);
  return { ...data, enabled, offline, loading, refresh };
}
export const OpsContext = createContext<ReturnType<typeof useOperations>>({
  ...empty,
  enabled: false,
  loading: false,
  offline: false,
  refresh: async () => {},
});
export function useOps() {
  return useContext(OpsContext);
}
const stamp = (date: string) => new Date(date).toLocaleString();
export function useAction() {
  const tr = useText(),
    { refresh } = useOps(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const locked = useRef(false);
  async function act(fn: () => Promise<unknown>) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      const summary =
        status === 409
          ? tr("Changed or expired. Review the latest state.", "状态已变更或已过期，请重新核对。")
          : status === 403
            ? tr("Signing disabled.", "签名未启用。")
            : status === 422
              ? tr("Request refused. Nothing was submitted.", "请求未通过校验，未提交任何操作。")
              : tr(
                  "Could not verify the result. Refresh before retrying.",
                  "无法核实结果，重试前请刷新。",
                );
      // The server reason (for example the order size limit) tells the user what to change.
      const refusal = e instanceof ApiError ? publicationRefusal(status, e.detail, tr) : undefined;
      setError(
        refusal
          ? tr("Request refused. ", "请求已拒绝。") + refusal
          : e instanceof ApiError && e.detail
            ? summary + " · " + e.detail
            : summary,
      );
    } finally {
      await refresh();
      locked.current = false;
      setBusy(false);
    }
  }
  return { act, busy, error };
}

export const workStates: Record<string, [string, string]> = {
  paused: ["Paused", "已暂停"],
  completed: ["Done", "已完成"],
  expired: ["Expired", "已过期"],
  cancelled: ["Cancelled", "已取消"],
  failed: ["Failed", "失败"],
};
const verdicts: Record<string, [string, string]> = {
  supported: ["Supported", "成立"],
  refuted: ["Not supported", "不成立"],
  mixed: ["Mixed", "部分成立"],
  inconclusive: ["Inconclusive", "无法判断"],
};
// One idea check: running, or the background agent's finding with its figures.
export function IdeaCard({ item }: { item: WorkItem }) {
  const tr = useText(),
    { spec: s, result: r } = item;
  return (
    <section className="op-card card idea-card" id={"work-" + item.id}>
      <div className="line">
        <strong>{s.title}</strong>
        <small>
          {item.state === "active"
            ? tr("Calculating…", "计算中…")
            : r.verdict
              ? tr(...verdicts[r.verdict])
              : workStates[item.state]
                ? tr(...workStates[item.state])
                : item.state}
        </small>
      </div>
      <small>
        {tr("Research period", "主研究区间")}
        {!!s.symbols?.length && " · " + s.symbols.join(", ")}
        {s.days && " · " + tr("Last ", "近 ") + s.days + tr(" days", " 天")}
      </small>
      <FindingSummary report={r} fallback={s.hypothesis} />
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
                ? tr("Comparison unavailable · ", "对照不可用 · ") + r.recentError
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
  );
}
function FindingSummary({ report, fallback }: { report: Finding; fallback?: string }) {
  const tr = useText();
  return (
    <>
      <p>{report.summary ?? fallback}</p>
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
      {!!report.caveats?.length && (
        <small>
          {tr("Limitations", "局限")} · {report.caveats.join(" · ")}
        </small>
      )}
      {!!report.sources?.length && (
        <small>
          {tr("Sources", "来源")} · {report.sources.join(" · ")}
        </small>
      )}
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
      <div className="line">
        <h2>{tr("Ideas", "想法验证")}</h2>
        <small>{tr("Checked against history in the background", "后台用历史数据验证")}</small>
      </div>
      {ideas.length ? (
        <div className="op-grid">
          {ideas.map((i) => (
            <IdeaCard item={i} key={i.id} />
          ))}
        </div>
      ) : (
        <p className="empty">
          {tr(
            "Ask AI Workspace to check an idea, for example how biotech did against the Nasdaq last quarter.",
            "在 AI Workspace 里让它验证一个想法，例如上个季度生物科技相对纳斯达克的表现。",
          )}
        </p>
      )}
    </section>
  );
}
// Only these states can still change on the exchange. Submitting is left to the worker.
const settling = ["unknown", "resting", "open", "partial"];
export function TradeReview({ item, inDialog }: { item: Trade; inDialog?: boolean }) {
  const tr = useText(),
    { busy, error, act } = useAction(),
    { signing, address } = useOps(),
    s = item.spec,
    r = item.result;
  const pending = item.state === "review",
    expired = Date.parse(item.expires ?? "") <= Date.now(),
    cancel = s.action === "cancel" || s.action === "cancel_all",
    order = s.action === "order" || s.action === "modify";
  return (
    <section className="op-card card">
      <div className="line">
        <strong>
          Testnet · {s.symbol || tr("all markets", "全部市场")} · {tradeLabel(s, tr)}
        </strong>
        <small>{pending && expired ? tr("Expired", "已过期") : receiptState(item.state, tr)}</small>
      </div>
      <small>{item.address}</small>
      {order && (
        <div>
          {s.quantity} {s.symbol} × ${s.price} · {s.tif}{" "}
          {s.notional && " · $" + Number(s.notional).toFixed(2)} {s.oid && "#" + s.oid}
        </div>
      )}
      {pending ? (
        <>
          <small>
            {tr("Valid until", "有效期至")} {stamp(item.expires!)}{" "}
            {s.tif === "Ioc" ? " · IOC ±0.5%" : ""}
          </small>
          {!signing && (
            <small>{tr("Read only · Testnet signing disabled", "只读 · 测试网签名未启用")}</small>
          )}
          {inDialog ? (
            <small>
              {tr("Review is managed in this chat.", "审批状态以本会话的复核记录为准。")}
            </small>
          ) : (
            <button
              className="primary"
              disabled={!signing || address !== item.address || expired || busy}
              onClick={() =>
                void act(() => research("trade", "POST", { id: item.id, operation: "confirm" }))
              }
            >
              {cancel
                ? tr("Confirm Testnet cancellation", "确认测试网撤单")
                : tr("Confirm Testnet request", "确认测试网请求")}
            </button>
          )}
        </>
      ) : (
        <>
          <span>
            {r.oid && "#" + r.oid} {r.reason}{" "}
            {r.count != null && r.count + tr(" cancelled", " 笔已撤")} {order && fillNotice(r, tr)}
          </span>
          {(settling.includes(item.state) || (item.state === "filled" && !r.fills)) && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() =>
                void act(() => research("trade", "POST", { id: item.id, operation: "reconcile" }))
              }
            >
              {tr("Check receipt", "核对回执")}
            </button>
          )}
        </>
      )}
      {error && <small role="alert">{error}</small>}
    </section>
  );
}

function Links({ items }: { items: LinkItem[] }) {
  return (
    <div className="op-links">
      {items.map((x) => (
        <a key={x.url} href={x.url} target="_blank" rel="noopener noreferrer">
          {x.title} <ExternalLink size={12} />
        </a>
      ))}
    </div>
  );
}
export function WorkCard({
  item,
  operation,
  go,
}: {
  item: WorkItem;
  operation?: string;
  go?: (path: string) => void;
}) {
  const tr = useText(),
    { busy, error, act } = useAction(),
    { events, trades, offline, address } = useOps();
  const [archiveRevision, archive] = useState<number>();
  const { spec: s, result: r } = item,
    strategy = item.kind === "strategy",
    draft = item.state === "draft",
    active = item.state === "active",
    ended = ["completed", "expired", "cancelled", "failed"].includes(item.state);
  const points = r.points?.map((x) => x[1]) ?? [],
    lo = Math.min(0, ...points),
    hi = Math.max(0, ...points);
  const history = events.filter((e) => e.ref === item.id && e.detail.items);
  const receipts = strategy ? trades.filter((trade) => trade.strategy === item.id) : [];
  if (item.kind === "idea") return <IdeaCard item={item} />;
  const blocked = strategy && !ended ? reviewBlock(s, address, tr) : undefined;
  const op = operation ?? (draft ? "start" : active ? "pause" : "resume");
  const label =
    op === "start"
      ? tr("Confirm & start", "确认并启动")
      : op === "pause"
        ? tr("Pause", "暂停")
        : op === "run"
          ? tr("Run now", "立即运行")
          : tr("Resume", "恢复");
  return (
    <section className="op-card card" tabIndex={-1} data-state={item.state} id={"work-" + item.id}>
      <div className="line">
        <strong>{s.name || s.query || s.symbol}</strong>
        <small>
          {draft
            ? tr("Review", "待确认")
            : active
              ? blocked
                ? tr("Tracking · Orders blocked", "跟踪中 · 已阻止送单")
                : tr("Running", "运行中")
              : workStates[item.state]
                ? tr(...workStates[item.state])
                : tr("Paused", "已暂停")}
        </small>
      </div>
      {strategy ? (
        <>
          {blocked ? (
            <p role="alert">
              Testnet · {s.symbol} · {blocked}
            </p>
          ) : (
            <small>
              {executionNotice(s.executionMode, tr, s.account)} · {s.symbol}
            </small>
          )}
          <div>
            {s.condition} · ${s.capital} / ${s.amount} · {s.hold} {tr("sessions", "交易日")}
          </div>
          {draft && s.symbol && (
            <small>
              {tr(
                "Confirm the rules, capital and per-order amount before publishing.",
                "发布前请核对规则、本金和每笔金额。",
              )}
            </small>
          )}
          {r.net != null && (
            <>
              <b>
                {tr("Simulated tracking P&L", "模拟跟踪盈亏")} {Number(r.net).toFixed(2)} USD
              </b>
              {points.length > 1 && (
                <svg viewBox="0 0 240 46" role="img" aria-label={tr("P&L curve", "盈亏曲线")}>
                  <polyline
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    points={points
                      .map((v, i) =>
                        [
                          (i * 240) / (points.length - 1),
                          42 - (38 * (v - lo)) / (hi - lo || 1),
                        ].join(","),
                      )
                      .join(" ")}
                  />
                </svg>
              )}
              <small>
                {r.cash != null &&
                  tr("Simulated cash", "模拟现金") + " $" + Number(r.cash).toFixed(2)}
                {r.quantity != null &&
                  " · " +
                    tr("Simulated position", "模拟持仓") +
                    " " +
                    Number(r.quantity).toFixed(5)}
                {r.price != null && " · " + (r.source ?? "") + " $" + r.price}
              </small>
            </>
          )}
          {!!r.changes?.length && (
            <details>
              <summary>{tr("Simulated fills", "前向模拟成交")}</summary>
              {r.changes.map((x, i) => (
                <div key={i}>
                  {x.day} · {x.side} · ${x.price}
                </div>
              ))}
            </details>
          )}
          {go && (
            <button className="subtle" onClick={() => go("experiment/" + item.source_id)}>
              {tr("Source experiment", "来源实验")}
            </button>
          )}
          {s.executionMode === "testnet" && !receipts.length && (
            <small>{tr("No recent Testnet receipts", "暂无近期 Testnet 回执")}</small>
          )}
          {s.executionMode === "testnet" && !!receipts.length && (
            <details>
              <summary>
                {tr("Recent Testnet receipts", "近期 Testnet 回执")} · {receipts.length}
              </summary>
              {receipts.map((trade) => (
                <div key={trade.id}>
                  {trade.result.oid && "#" + trade.result.oid + " · "}
                  {receiptState(trade.state, tr)} · {fillNotice(trade.result, tr)}
                </div>
              ))}
            </details>
          )}
          {s.executionMode === "testnet" && item.testnet?.net != null && (
            <small>
              {tr("Testnet ledger · gross P&L", "测试网账本 · 毛盈亏")} $
              {Number(item.testnet.net).toFixed(2)} · {Number(item.testnet.quantity)} {s.symbol}
              {item.testnet.busy && tr(" · Reconciling", " · 对账中")}
            </small>
          )}
        </>
      ) : (
        <>
          <div>
            {s.source ??
              s.symbol +
                " " +
                (s.direction === "above" ? "≥" : "≤") +
                (s.basis === "utc_open"
                  ? (s.direction === "above" ? " +" : " −") +
                    s.threshold +
                    tr("% · UTC open", "% · 相对 UTC 开盘")
                  : " $" + s.threshold)}{" "}
            · {s.dailyAt ? s.dailyAt + " " + s.zone : tr("Every", "每") + " " + s.interval + "s"}
          </div>
          {r.price && (
            <b>
              ${r.price} · {r.source} {r.change && " · " + Number(r.change).toFixed(2) + "%"}
            </b>
          )}
          {r.items && (
            <>
              <small>
                {r.newCount} {tr("new results", "条新结果")}
              </small>
              <Links items={r.items} />
            </>
          )}
          {history.length > 1 && (
            <details>
              <summary>{tr("Previous reports", "往期报告")}</summary>
              {history.slice(1).map((e) => (
                <section key={e.id}>
                  <small>{stamp(e.created)}</small>
                  <Links items={e.detail.items!} />
                </section>
              ))}
            </details>
          )}
        </>
      )}
      {item.kind === "alert" && <AlertHistory key={item.id} item={item} />}
      {item.kind === "alert" && s.side && s.usd && (
        <small>
          {tr("When it fires", "触发后")} ·{" "}
          {s.side === "buy" ? tr("buy", "买入") : tr("sell", "卖出")} ${s.usd} ·{" "}
          {tr("one Testnet attempt with signing", "需启用签名，仅尝试一次 Testnet 下单")}
        </small>
      )}
      {r.expiresAt && !ended && (
        <small>
          {tr("Expires", "到期")} · {stamp(r.expiresAt)}
        </small>
      )}
      {draft && !strategy && (
        <small>
          {s.side
            ? tr(
                "Approval activates the condition. Check receipts for fills.",
                "批准后生效，成交以回执为准。",
              )
            : tr(
                "First run on confirmation. No automatic orders.",
                "确认后首次执行。不会自动下单。",
              )}
        </small>
      )}
      {active && (
        <small>
          {tr("Next check", "下次检查")} · {stamp(item.due)}
        </small>
      )}
      {item.error && <small role="alert">{item.error}</small>}
      <div className="actions start">
        {!ended && !(draft && (s.side || strategy)) && (
          <button
            className={draft ? "primary" : "secondary"}
            disabled={busy || offline || (!!blocked && op !== "pause")}
            onClick={() => void act(() => command(item, op))}
          >
            {active ? <Pause size={14} /> : <Play size={14} />}
            {label}
          </button>
        )}
        {!ended &&
          !draft &&
          (item.kind === "alert" || strategy) &&
          (strategy && archiveRevision === item.revision ? (
            <>
              <small>
                {tr(
                  "Stop tracking and archive? This cannot be resumed. Existing positions remain open.",
                  "停止跟踪并归档？归档后无法恢复，已有持仓不会平仓。",
                )}
              </small>
              <button className="secondary" disabled={busy} onClick={() => archive(undefined)}>
                {tr("Back", "返回")}
              </button>
              <button
                className="subtle"
                disabled={busy || offline}
                onClick={() =>
                  void act(async () => {
                    archive(undefined);
                    await command(item, "cancel");
                  })
                }
              >
                {tr("Confirm archive", "确认归档")}
              </button>
            </>
          ) : (
            <button
              className="subtle"
              disabled={busy || offline}
              onClick={() =>
                strategy ? archive(item.revision) : void act(() => command(item, "cancel"))
              }
            >
              <X size={14} />
              {strategy ? tr("Archive", "归档") : tr("Cancel", "取消")}
            </button>
          ))}
        {active && !operation && item.kind === "task" && (
          <button
            className="subtle"
            disabled={busy}
            onClick={() => void act(() => command(item, "run"))}
          >
            <RefreshCw size={14} />
            {tr("Run now", "立即运行")}
          </button>
        )}
      </div>
      {error && <small role="alert">{error}</small>}
    </section>
  );
}

export function ChatOperation({
  link,
  inDialog,
  openServer,
}: {
  link: OpLink;
  inDialog?: boolean;
  openServer: (kind: string, id: string) => void;
}) {
  const { items, trades, refresh } = useOps(),
    tr = useText(),
    [checked, check] = useState(false);
  const item: Op | undefined = [...items, ...trades].find((x) => x.id === link.id);
  // Fetch once for a card that is not in the shared list yet, not once per mounted card.
  useEffect(() => {
    if (item || checked) return;
    void refresh().finally(() => check(true));
  }, [item, checked, refresh]);
  if (!item)
    return (
      <small>
        {checked
          ? tr(
              "Server record unavailable or older than the recent list.",
              "服务端记录不可用或不在最近列表中。",
            )
          : tr("Checking server record…", "正在核实服务端记录…")}
      </small>
    );
  if (item.kind === "trade") return <TradeReview item={item} inDialog={inDialog} />;
  return (
    <ChatRecord
      op={chatCommand(link, item)}
      item={item}
      open={() => openServer(item.kind, item.id)}
    />
  );
}

function ChatRecord({
  item,
  open,
  op,
}: {
  op?: ReturnType<typeof chatCommand>;
  item: WorkItem;
  open: () => void;
}) {
  const tr = useText(),
    { busy, act, error } = useAction(),
    { offline, address } = useOps();
  const { kind, spec: s, state, result } = item;
  const active = state === "active",
    relative = s.basis === "utc_open",
    above = s.direction === "above";
  const name =
    kind === "alert" && relative
      ? s.symbol +
        " " +
        (above ? "≥ +" : "≤ −") +
        s.threshold +
        tr("% vs UTC open", "% · 相对 UTC 开盘")
      : itemName(item);
  const status =
    kind === "idea" && active
      ? tr("Calculating", "计算中")
      : kind === "idea" && result.verdict
        ? tr(...verdicts[result.verdict])
        : receiptState(state, tr);
  return (
    <section className="chat-record">
      <strong>{name}</strong>
      <small>{status}</small>
      <div>
        {op && (
          <button
            type="button"
            disabled={
              offline ||
              busy ||
              (op !== "pause" && kind === "strategy" && !!reviewBlock(s, address, tr))
            }
            onClick={() => void act(() => command(item, op))}
          >
            {op === "run"
              ? tr("Run now", "立即运行")
              : op === "pause"
                ? tr("Pause", "暂停")
                : tr("Resume", "恢复")}
          </button>
        )}
        <button type="button" onClick={open}>
          {tr("Details", "详情")} <ExternalLink size={12} />
        </button>
      </div>
      {kind === "alert" && s.side && (
        <small className="record-detail">
          Testnet · {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${s.usd}{" "}
          {s.reduce && tr("· Reduce only", "· 仅减仓")} ·{" "}
          {tr("One attempt with signing", "需签名，仅尝试一次")}
        </small>
      )}
      {kind === "strategy" && (
        <small className="record-detail">
          {reviewBlock(s, address, tr) ?? executionNotice(s.executionMode, tr, s.account)}
        </small>
      )}
      {(error || item.error) && (
        <small className="record-detail" role="alert">
          {error || item.error}
        </small>
      )}
    </section>
  );
}

export function PublicationAccount({ spec }: { spec?: WorkItem["spec"] }) {
  const tr = useText(),
    { address, signing, loading, offline } = useOps();
  const blocked = spec && reviewBlock(spec, address, tr);
  const mask = (value?: string | null) =>
    value
      ? value.length > 10
        ? value.slice(0, 6) + "…" + value.slice(-4)
        : "••••"
      : tr("Not connected", "未绑定");
  return (
    <>
      {spec?.executionMode === "testnet" && (
        <small>
          {tr("Account at review", "复核绑定账户")} ·{" "}
          {spec.account === undefined
            ? tr("Not recorded in this older draft", "旧版草稿未记录")
            : mask(spec.account)}
        </small>
      )}
      {offline || loading ? (
        <small role="status">{tr("Account status unavailable", "暂时无法核实账户状态")}</small>
      ) : (
        <>
          <small>
            {tr("Current Testnet account", "当前 Testnet 账户")} · {mask(address)} ·{" "}
            {signing ? tr("Signing enabled", "已启用签名") : tr("Signing disabled", "未启用签名")}
          </small>
          {blocked && <p role="alert">{blocked}</p>}
        </>
      )}
    </>
  );
}

export function ForwardForm({ trial, done }: { trial: Trial; done?: () => void }) {
  const tr = useText(),
    { items, enabled, loading, offline, address } = useOps(),
    { busy, error, act } = useAction(),
    [preview, setPreview] = useState<WorkItem>(),
    [published, setPublished] = useState<WorkItem>(),
    review = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (preview) review.current?.focus();
  }, [preview]);
  const active = items.find((x) => publishedStrategy(x) && x.source_id === trial.id) ?? published;
  if (!enabled || !trial.remote || !eligibleExperiment(trial)) return null;
  if (active) return <WorkCard item={active} />;
  const p = trial.remote.plan;
  const blocked = preview && reviewBlock(preview.spec, address, tr);
  const stale =
    preview &&
    items.some(
      (item) =>
        item.id === preview.id && (item.state !== "draft" || item.revision !== preview.revision),
    );
  return (
    <form
      className="op-card card"
      onSubmit={(e) => {
        e.preventDefault();
        if (preview || busy || loading || offline) return;
        const form = new FormData(e.currentTarget);
        void act(async () => {
          const item = await prepare<WorkItem>({
            kind: "publish",
            target: trial.id,
            capital: Number(form.get("capital")),
            usd: Number(form.get("amount")),
          });
          if (item.kind !== "strategy" || item.state !== "draft" || item.source_id !== trial.id)
            throw new ApiError(409, "");
          setPreview(item);
        });
      }}
    >
      <strong>
        {tr("Forward tracking", "前向跟踪")} · {p.name}
      </strong>
      <PublicationAccount spec={preview?.spec} />
      {!preview && (
        <small>
          {tr(
            "Testnet requires 10–1000 USD per order and can submit orders automatically with signing enabled. Simulation never sends orders.",
            "Testnet 每笔 10–1000 USD，启用签名后可能自动下单。仅模拟模式不会送单。",
          )}
        </small>
      )}
      <div className="op-fields">
        <label>
          {tr("Capital · USD", "初始本金 · USD")}
          <input
            required
            disabled={busy || !!preview}
            min="1"
            step="0.01"
            name="capital"
            type="number"
            defaultValue={p.capital}
          />
        </label>
        <label>
          {tr("Per order · USD", "每笔金额 · USD")}
          <input
            required
            disabled={busy || !!preview}
            min="1"
            step="0.01"
            name="amount"
            type="number"
            defaultValue={p.amount}
          />
        </label>
      </div>
      {preview ? (
        <>
          <div role="status" tabIndex={-1} ref={review}>
            {stale && (
              <p role="alert">
                {tr("This draft changed. Review again.", "草稿已变更，请重新复核。")}
              </p>
            )}
            {!blocked && !stale && (
              <b>{executionNotice(preview.spec.executionMode, tr, preview.spec.account)}</b>
            )}
            <p>
              {preview.spec.symbol} · {preview.spec.condition} · {preview.spec.hold}{" "}
              {tr("sessions", "交易日")}
            </p>
            <small>
              {tr("Capital", "本金")} ${preview.spec.capital} · {tr("Per order", "每笔")} $
              {preview.spec.amount}
            </small>
          </div>
          <div className="actions start">
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => setPreview(undefined)}
            >
              {blocked || stale ? tr("Review again", "重新复核") : tr("Edit amounts", "修改金额")}
            </button>
            <button
              type="button"
              className="primary"
              disabled={
                busy ||
                loading ||
                offline ||
                !!blocked ||
                !!stale ||
                !hasExecutionMode(preview.spec)
              }
              onClick={() =>
                void act(async () => {
                  try {
                    const started = await command(preview, "start");
                    if (
                      started?.kind !== "strategy" ||
                      started.id !== preview.id ||
                      started.state !== "active" ||
                      started.source_id !== trial.id ||
                      started.spec.executionMode !== preview.spec.executionMode ||
                      (preview.spec.executionMode === "testnet" &&
                        (started.spec.account !== preview.spec.account ||
                          started.spec.amount !== preview.spec.amount ||
                          started.spec.capital !== preview.spec.capital))
                    )
                      throw new ApiError(409, "");
                    setPublished(started);
                    done?.();
                  } finally {
                    setPreview(undefined);
                  }
                })
              }
            >
              {preview.spec.executionMode === "simulation"
                ? tr("Confirm simulation", "确认模拟跟踪")
                : tr("Confirm publication", "确认发布")}
            </button>
          </div>
        </>
      ) : (
        <button type="submit" className="primary" disabled={busy || loading || offline}>
          {tr("Preview execution mode", "预览执行模式")}
        </button>
      )}
      {error && <small role="alert">{error}</small>}
    </form>
  );
}
