import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Play, Pause, RefreshCw, ExternalLink, X } from "lucide-react";
import { ApiError, research } from "../lib/research";
import {
  command,
  prepare,
  serverItems,
  tabKind,
  tradeLabel,
  type Op,
  type Ops,
  type OpLink,
  type SignalTab,
  type Trade,
  type WorkItem,
  type LinkItem,
} from "../lib/operations";
import type { Trial } from "../lib/studio";
import { useText } from "./language";

const empty: Ops = { items: [], trades: [], events: [], unread: 0, signing: false };
export function useOperations(enabled: boolean) {
  const [data, set] = useState(empty),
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
    }
  }, [enabled]);
  useEffect(() => {
    if (!enabled) return;
    void refresh();
    const timer = setInterval(refresh, 6000);
    return () => clearInterval(timer);
  }, [enabled, refresh]);
  return { ...data, enabled, offline, refresh };
}
export const OpsContext = createContext<ReturnType<typeof useOperations>>({
  ...empty,
  enabled: false,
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
  async function act(fn: () => Promise<unknown>) {
    if (busy) return;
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
      setError(e instanceof ApiError && e.detail ? summary + " · " + e.detail : summary);
    } finally {
      await refresh();
      setBusy(false);
    }
  }
  return { act, busy, error };
}

const tradeStates: Record<string, [string, string]> = {
  review: ["Review", "待确认"],
  submitting: ["Submitting", "提交中"],
  unknown: ["Awaiting receipt", "待核对回执"],
  resting: ["Resting", "挂单中"],
  open: ["Resting", "挂单中"],
  partial: ["Partially filled", "部分成交"],
  filled: ["Filled", "已成交"],
  cancelled: ["Cancelled", "已撤单"],
  canceled: ["Cancelled", "已撤单"],
  rejected: ["Rejected", "已拒绝"],
  expired: ["Expired", "已过期"],
  applied: ["Applied", "已生效"],
  triggered: ["Triggered", "已触发"],
};
const workStates: Record<string, [string, string]> = {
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
            ? tr("Checking in the background…", "后台验证中…")
            : r.verdict
              ? tr(...verdicts[r.verdict])
              : workStates[item.state]
                ? tr(...workStates[item.state])
                : item.state}
        </small>
      </div>
      <small>
        {s.symbols?.join(", ")} · {tr("last", "最近")} {s.days} {tr("days", "天")}
      </small>
      <p>{r.summary ?? s.hypothesis}</p>
      {!!r.figures?.length && (
        <div className="idea-figures">
          {r.figures.map((f) => (
            <span key={f.label}>
              <small>{f.label}</small>
              <b>{f.value}</b>
            </span>
          ))}
        </div>
      )}
      {r.period && <small>{r.period}</small>}
      {!!r.caveats?.length && <small>{r.caveats.join(" · ")}</small>}
      {!!r.sources?.length && <small>{r.sources.join(" · ")}</small>}
      {item.error && <small role="alert">{item.error}</small>}
    </section>
  );
}
export function IdeaList() {
  const { items, enabled } = useOps(),
    tr = useText();
  const ideas = items.filter((i) => i.kind === "idea");
  if (!enabled) return null;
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
// One-off tracked conditions, such as "if ETH drops 3% today, buy $100".
export function Tracking({ query }: { query: string }) {
  const { items, offline, enabled } = useOps(),
    tr = useText();
  const tracked = serverItems(items, "alert", query);
  const live = tracked.filter((i) => i.state === "active" || i.state === "paused");
  const done = tracked.filter((i) => i.state !== "active" && i.state !== "paused");
  return (
    <>
      {offline && <p role="alert">{tr("Server sync interrupted", "服务端同步中断")}</p>}
      {!enabled && (
        <p className="empty">{tr("Sign in to track conditions on the server.", "登录后可在服务端跟踪条件。")}</p>
      )}
      {enabled && !tracked.length && (
        <p className="empty">
          {tr(
            "Ask AI Workspace, for example: if ETH drops 3% today, buy $100.",
            "在 AI Workspace 中设置，例如：ETH 今天跌 3% 就买 100 美元。",
          )}
        </p>
      )}
      {live.length > 0 && (
        <div className="op-grid">
          {live.map((x) => (
            <WorkCard item={x} key={x.id} />
          ))}
        </div>
      )}
      {done.length > 0 && (
        <details className="tracking-done">
          <summary>
            {tr("Finished", "已结束")} · {done.length}
          </summary>
          <div className="op-grid">
            {done.map((x) => (
              <WorkCard item={x} key={x.id} />
            ))}
          </div>
        </details>
      )}
    </>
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
        <small>
          {pending && expired
            ? tr("Expired", "已过期")
            : tradeStates[item.state]
              ? tr(...tradeStates[item.state])
              : item.state}
        </small>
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
            <small>{tr("Waiting for your decision in the dialog", "等待你在弹窗中决定")}</small>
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
            {r.oid && "#" + r.oid} {r.reason} {r.count && r.count + tr(" cancelled", " 笔已撤")}{" "}
            {!cancel && Number(r.totalSz) > 0 && tr("Filled", "已成交") + " " + r.totalSz}{" "}
            {!cancel && r.avgPx && " @ " + r.avgPx}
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
    { events, refresh, address } = useOps();
  const { spec: s, result: r } = item,
    strategy = item.kind === "strategy",
    draft = item.state === "draft",
    active = item.state === "active",
    ended = ["completed", "expired", "cancelled", "failed"].includes(item.state);
  const points = r.points?.map((x) => x[1]) ?? [],
    lo = Math.min(0, ...points),
    hi = Math.max(0, ...points);
  const history = events.filter((e) => e.ref === item.id && e.detail.items);
  if (item.kind === "idea") return <IdeaCard item={item} />;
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
    <section className="op-card card" id={"work-" + item.id}>
      <div className="line">
        <strong>{s.name || s.query || s.symbol}</strong>
        <small>
          {draft
            ? tr("Review", "待确认")
            : active
              ? tr("Running", "运行中")
              : workStates[item.state]
                ? tr(...workStates[item.state])
                : tr("Paused", "已暂停")}
        </small>
      </div>
      {strategy ? (
        <>
          <small>
            {(r.source ? r.source.includes("Testnet") : s.source === "hyperliquid")
              ? tr(
                  "Testnet · each signal places its order automatically",
                  "Testnet · 每个信号自动下单",
                )
              : tr("Simulated · not tradable on Testnet", "模拟 · Testnet 无此标的")}{" "}
            · {s.symbol}
          </small>
          <div>
            {s.condition} · ${s.capital} / ${s.amount} · {s.hold} {tr("sessions", "交易日")}
          </div>
          {draft && s.symbol && (
            <small>
              {tr(
                "Confirm the rules, capital and per-buy amount before publishing.",
                "发布前请核对规则、本金和每次买入金额。",
              )}
            </small>
          )}
          {r.net != null && (
            <>
              <b>
                {tr("Tracking P&L", "跟踪盈亏")} {Number(r.net).toFixed(2)} USD
              </b>
              {points.length > 1 && (
                <svg viewBox="0 0 240 46" role="img" aria-label={tr("P&L curve", "盈亏曲线")}>
                  <polyline
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    points={points
                      .map((v, i) =>
                        [(i * 240) / (points.length - 1), 42 - (38 * (v - lo)) / (hi - lo || 1)].join(
                          ",",
                        ),
                      )
                      .join(" ")}
                  />
                </svg>
              )}
              <small>
                {tr("Cash", "现金")} ${Number(r.cash).toFixed(2)} · {tr("Position", "持仓")}{" "}
                {Number(r.quantity).toFixed(5)} · {r.source} ${r.price}
              </small>
            </>
          )}
          {!!r.changes?.length && (
            <details>
              <summary>{tr("Forward fills", "前向模拟成交")}</summary>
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
          {item.testnet && item.testnet.net != null && (
            <small>
              {tr("Testnet fills · gross P&L", "测试网成交 · 毛盈亏")} $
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
                  ? (s.direction === "above" ? " +" : " −") + s.threshold + "% · UTC open"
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
      {s.side && s.usd && (
        <small>
          {tr("When it fires", "触发后")} ·{" "}
          {s.side === "buy" ? tr("buy", "买入") : tr("sell", "卖出")} ${s.usd} ·{" "}
          {tr("placed on Testnet automatically, once", "自动在 Testnet 下单一次")}
        </small>
      )}
      {r.expiresAt && !ended && (
        <small>
          {tr("Expires", "到期")} · {stamp(r.expiresAt)}
        </small>
      )}
      {draft && (
        <small>
          {s.side
            ? tr("Approve to arm it. The order is placed when it fires.", "批准后生效，触发时自动下单。")
            : tr("First run on confirmation. No automatic orders.", "确认后首次执行。不会自动下单。")}
        </small>
      )}
      {active && (
        <small>
          {tr("Next check", "下次检查")} · {stamp(item.due)}
        </small>
      )}
      {item.error && <small role="alert">{item.error}</small>}
      <div className="actions start">
        {!ended && !(draft && s.side) && (
          <button
            className={draft ? "primary" : "secondary"}
            disabled={busy}
            onClick={() => void act(() => command(item, op))}
          >
            {active ? <Pause size={14} /> : <Play size={14} />}
            {label}
          </button>
        )}
        {!ended && !draft && (item.kind === "alert" || strategy) && (
          <button className="subtle" disabled={busy} onClick={() => void act(() => command(item, "cancel"))}>
            <X size={14} />
            {tr("Cancel", "取消")}
          </button>
        )}
        {active && !operation && item.kind !== "alert" && (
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

export function ChatOperation({ link, inDialog }: { link: OpLink; inDialog?: boolean }) {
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
          ? tr("Server record unavailable or older than the recent list.", "服务端记录不可用或不在最近列表中。")
          : tr("Checking server record…", "正在核实服务端记录…")}
      </small>
    );
  if (item.kind === "trade") return <TradeReview item={item} inDialog={inDialog} />;
  return (
    <WorkCard item={item} operation={item.revision === link.revision ? link.operation : undefined} />
  );
}

export function ForwardForm({ trial, done }: { trial: Trial; done?: () => void }) {
  const tr = useText(),
    { items, enabled } = useOps(),
    { busy, error, act } = useAction();
  const active = items.find((x) => x.source_id === trial.id && x.state !== "draft");
  if (!enabled || !trial.remote || !trial.result?.fills.length) return null;
  if (active) return <WorkCard item={active} />;
  const p = trial.remote.plan;
  return (
    <form
      className="op-card card"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        void act(async () => {
          const item = await prepare<WorkItem>({
            kind: "publish",
            target: trial.id,
            capital: Number(form.get("capital")),
            usd: Number(form.get("amount")),
          });
          await command(item, "start");
          done?.();
        });
      }}
    >
      <strong>
        {tr("Start forward tracking", "启动前向跟踪")} · {p.name}
      </strong>
      <small>
        {tr(
          "Approving runs it on Testnet: each signal places its order automatically within these amounts. Symbols not on Testnet are simulated.",
          "批准后在 Testnet 运行：每个信号按以下金额自动下单。Testnet 没有的标的会模拟运行。",
        )}
      </small>
      <div className="op-fields">
        <label>
          {tr("Capital · USD", "初始本金 · USD")}
          <input required min="1" step="0.01" name="capital" type="number" defaultValue={p.capital} />
        </label>
        <label>
          {tr("Per buy · USD", "每次买入 · USD")}
          <input required min="1" step="0.01" name="amount" type="number" defaultValue={p.amount} />
        </label>
      </div>
      <button className="primary" disabled={busy}>
        {tr("Approve & run on Testnet", "批准并在 Testnet 运行")}
      </button>
      {error && <small role="alert">{error}</small>}
    </form>
  );
}

export function ServerSignals({ tab, query }: { tab: SignalTab; query: string }) {
  const { items, offline, enabled } = useOps(),
    tr = useText();
  const published = serverItems(items, tabKind(tab));
  const jobs = serverItems(published, tabKind(tab), query);
  // Price conditions live on the Tracking page; this tab only points there.
  if (tab === "alerts")
    return enabled ? (
      <p className="empty">
        {tr("Price conditions and one-off trades are on", "价格条件和一次性交易任务在")}{" "}
        <a href="#tracking">{tr("Tracking", "跟踪任务")}</a> · {published.length}
      </p>
    ) : null;
  return (
    <>
      {offline && <p role="alert">{tr("Server sync interrupted", "服务端同步中断")}</p>}
      {jobs.length > 0 && (
        <div className="op-grid">
          {jobs.map((x) => (
            <WorkCard item={x} key={x.id} />
          ))}
        </div>
      )}
      {enabled && !published.length && (
        <p className="empty">
          {tr("Ask AI Workspace to schedule research.", "在 AI Workspace 中创建定时研究。")}
        </p>
      )}
    </>
  );
}
export function Audit() {
  const { events } = useOps(),
    tr = useText();
  if (!events.length) return null;
  return (
    <details className="card op-card" open>
      <summary>
        {tr("Server activity", "服务端记录")} · {events.length}
      </summary>
      <div className="op-log">
        {events.map((e) => (
          <div className="line" key={e.id}>
            <span>
              {e.kind} · {e.title}
            </span>
            <small>{stamp(e.created)}</small>
          </div>
        ))}
      </div>
    </details>
  );
}
