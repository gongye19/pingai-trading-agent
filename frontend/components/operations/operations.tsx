import type { Publication } from "../../lib/api/strategy-advice";
import { changedAgent } from "../../lib/accounts/execution";
import { AccessLink, cannotActivate } from "../accounts/wallet-access";
import { accountSnapshot, lostBinding } from "../../lib/accounts/account-snapshot";
import { monitorPage, signalLabel } from "../../lib/signals/monitors";
import {
  reviewBlock,
  publicationRefusal,
  eligibleExperiment,
  publishedStrategy,
} from "../../lib/strategies/strategy-board";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Play, Pause, RefreshCw, ExternalLink, X } from "lucide-react";
import { MonitorActions } from "../signals/monitor-actions";
import { chatCommand } from "../../lib/chat/sessions";
import { RecordCard } from "../chat/record-card";
import {
  executionNotice,
  fillNotice,
  tradeSize,
  tradeSymbol,
  canCheckReceipt,
  tradeTerms,
  tradeReceipt,
  incompleteTrade,
  hasExecutionMode,
  receiptState,
} from "../../lib/accounts/execution";
import { ApiError, research } from "../../lib/api/research";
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
  type LinkItem,
} from "../../lib/api/operations";
import type { Trial } from "../../lib/local/studio";
import { useText } from "../shared/language";

const empty: Ops = {
  items: [],
  trades: [],
  events: [],
  notifications: [],
  unread: 0,
  signing: false,
};
export function useOperations(enabled: boolean, owner?: string) {
  const [data, set] = useState(empty),
    [loading, load] = useState(enabled),
    [offline, fail] = useState(false);
  const account = useMemo(
    () => accountSnapshot(enabled ? owner : undefined, data.address),
    [enabled, owner, data.address],
  );
  const binding = useRef(0);
  const forgetAccount = useCallback(() => {
    binding.current++;
    set((prev) => ({ ...prev, address: undefined, signing: false, agentId: null, trades: [] }));
  }, []);
  const inFlight = useRef<Promise<void> | null>(null);
  const again = useRef(false);
  const refresh = useCallback(async () => {
    if (!enabled) return;
    // Commands finishing during a poll need one fresh read after it, never a parallel one.
    if (inFlight.current) {
      again.current = true;
      return inFlight.current;
    }
    inFlight.current = (async () => {
      do {
        again.current = false;
        const before = binding.current;
        try {
          const next = await research<Ops>("operations");
          if (binding.current !== before) continue;
          set({
            ...next,
            notifications: next.notifications ?? [],
            unread: next.notifications ? next.unread : 0,
          });
          fail(false);
        } catch (error) {
          if (lostBinding(error)) forgetAccount();
          fail(true);
        } finally {
          load(false);
        }
      } while (again.current);
      inFlight.current = null;
    })();
    return inFlight.current;
  }, [enabled, forgetAccount]);
  const checking = data.items.some((item) => item.kind === "idea" && item.state === "active");
  useEffect(() => {
    if (enabled) void refresh();
  }, [enabled, refresh]);
  useEffect(() => {
    if (!enabled) return;
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    function schedule() {
      if (stopped) return;
      clearTimeout(timer);
      timer = setTimeout(
        async () => {
          await (inFlight.current ?? refresh());
          schedule();
        },
        checking && !document.hidden ? 1500 : 6000,
      );
    }
    schedule();
    document.addEventListener("visibilitychange", schedule);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", schedule);
    };
  }, [enabled, refresh, checking]);
  return { ...data, enabled, offline, loading, refresh, account, forgetAccount };
}
export const OpsContext = createContext<ReturnType<typeof useOperations>>({
  ...empty,
  account: undefined,
  forgetAccount: () => {},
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
export const verdicts: Record<string, [string, string]> = {
  supported: ["Supported", "成立"],
  refuted: ["Not supported", "不成立"],
  mixed: ["Mixed", "部分成立"],
  inconclusive: ["Inconclusive", "无法判断"],
};
// Only these states can still change on the exchange. Submitting is left to the worker.
export function TradeReview({ item, inDialog }: { item: Trade; inDialog?: boolean }) {
  const tr = useText(),
    { busy, error, act } = useAction(),
    { signing, address, agentId } = useOps(),
    s = item.spec;
  const pending = item.state === "review",
    expired = !(Date.parse(item.expires ?? "") > Date.now()),
    cancel = s.action === "cancel" || s.action === "cancel_all" || s.action === "twap_cancel",
    size = tradeSize(s),
    terms = tradeTerms(s, tr);
  return (
    <section className="op-card card">
      <div className="line">
        <strong>
          Testnet · {tradeSymbol(s) || tr("all markets", "全部市场")} · {tradeLabel(s, tr)}
        </strong>
        <small>{pending && expired ? tr("Expired", "已过期") : receiptState(item.state, tr)}</small>
      </div>
      <small>{item.address}</small>
      {size && <div>{size}</div>}
      {terms && <small>{terms}</small>}
      {pending ? (
        <>
          <small>
            {tr("Valid until", "有效期至")} {item.expires ? stamp(item.expires) : "—"}
          </small>
          {!signing && (
            <small>{tr("Read only · Testnet signing disabled", "只读 · 测试网签名未启用")}</small>
          )}
          {incompleteTrade(s) && (
            <small role="alert">
              {tr(
                "Incomplete order details. Request a new review.",
                "订单信息不完整，请重新复核。",
              )}
            </small>
          )}
          {changedAgent(s, agentId) && (
            <small role="alert">
              {tr(
                "Signing authority changed. Request a new review.",
                "签名授权已变更，请重新申请复核。",
              )}
            </small>
          )}
          {inDialog ? (
            <small>
              {tr("Review is managed in this chat.", "审批状态以本会话的复核记录为准。")}
            </small>
          ) : (
            <button
              className="primary"
              disabled={
                !signing ||
                !address ||
                incompleteTrade(s) ||
                changedAgent(s, agentId) ||
                address !== item.address ||
                expired ||
                busy
              }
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
          <span>{tradeReceipt(item, tr)}</span>
          {canCheckReceipt(item) && (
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
    { events, trades, offline, address, signing, agentId } = useOps();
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
  const blocked = strategy && !ended ? reviewBlock(s, address, tr, agentId) : undefined;
  const status = draft
    ? tr("Review", "待确认")
    : active
      ? blocked
        ? tr("Tracking · Orders blocked", "跟踪中 · 已阻止送单")
        : tr("Running", "运行中")
      : workStates[item.state]
        ? tr(...workStates[item.state])
        : tr("Paused", "已暂停");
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
    <section className="op-card card" tabIndex={-1} data-state={item.state}>
      <div className="line">
        <strong>{s.name || s.query || s.symbol}</strong>
        <small>{status}</small>
      </div>
      {strategy ? (
        <>
          {blocked ? (
            <p role="alert">
              Testnet · {s.symbol} · {blocked}
            </p>
          ) : (
            <small>
              {ended && s.executionMode === "testnet"
                ? tr("Testnet · Tracking stopped", "Testnet · 已停止跟踪")
                : executionNotice(s.executionMode, tr, s.account)}
              {" · " + s.symbol}
            </small>
          )}

          {!ended && !blocked && s.executionMode === "testnet" && <PublicationAccount spec={s} />}
          <dl className="strategy-facts">
            <div>
              <dt>{tr("Direction", "方向")}</dt>
              <dd>
                {s.side === "long"
                  ? tr("Long", "做多")
                  : s.side === "short"
                    ? tr("Short", "做空")
                    : "—"}
              </dd>
            </div>
            {s.source && (
              <div>
                <dt>{tr("Signal data", "信号行情")}</dt>
                <dd>
                  {s.source === "hyperliquid"
                    ? "Hyperliquid"
                    : s.source === "yahoo"
                      ? "Yahoo Finance"
                      : s.source}
                </dd>
              </div>
            )}
            <div>
              <dt>{tr("Entry rule", "入场条件")}</dt>
              <dd>{s.condition || "—"}</dd>
            </div>
            <div>
              <dt>{tr("Holding period", "持有期")}</dt>
              <dd>
                {s.hold ?? "—"} {tr("sessions", "交易日")}
              </dd>
            </div>
            <div>
              <dt>{tr("Initial capital", "初始本金")}</dt>
              <dd>{s.capital ?? "—"} USD</dd>
            </div>
            <div>
              <dt>{tr("Per order", "每笔委托")}</dt>
              <dd>{s.amount ?? "—"} USD</dd>
            </div>
            <div>
              <dt>{tr("Revision", "版本")}</dt>
              <dd>{item.revision}</dd>
            </div>
            {r.activeSince && (
              <div>
                <dt>{tr("Active since", "跟踪开始")}</dt>
                <dd>{stamp(r.activeSince)}</dd>
              </div>
            )}
            {r.checkedAt && (
              <div>
                <dt>{tr("Last check", "最近检查")}</dt>
                <dd>{stamp(r.checkedAt)}</dd>
              </div>
            )}
          </dl>
          {draft && s.symbol && (
            <small>
              {tr(
                "Confirm the rules, capital and per-order amount before publishing.",
                "发布前请核对规则、本金和每笔金额。",
              )}
            </small>
          )}
          {s.executionMode === "simulation" && r.net != null && (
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
          {s.executionMode === "simulation" && !!r.changes?.length && (
            <details>
              <summary>{tr("Simulated fills", "前向模拟成交")}</summary>
              {r.changes.map((x, i) => (
                <div key={i}>
                  {x.day} · {x.side} · ${x.price}
                </div>
              ))}
            </details>
          )}
          {s.executionMode === "simulation" && !r.changes?.length && !draft && (
            <small>{tr("No recorded simulated fills", "暂无模拟成交记录")}</small>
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
      {!ended && item.kind === "alert" && s.side && <AccessLink need="signing" />}
      {item.error && <small role="alert">{item.error}</small>}
      <div className="actions start">
        {!ended && !(draft && (s.side || strategy)) && (
          <button
            className={draft ? "primary" : "secondary"}
            disabled={
              busy ||
              offline ||
              (op !== "pause" && (!!blocked || cannotActivate(item, address, signing, agentId)))
            }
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
  openServer,
}: {
  link: OpLink;
  openServer: (kind: string, id: string) => void;
}) {
  const { items, trades, refresh, address, agentId } = useOps(),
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
  if (
    link.operation === "delete" &&
    (item.kind === "trade" || chatCommand(link, item) !== "delete")
  )
    return (
      <small>
        {tr(
          "Deletion request expired. Review the latest task.",
          "删除请求已失效，请重新核对任务。",
        )}
      </small>
    );
  const open = () => openServer(item.kind, item.id);
  const status = receiptState(item.state, tr);
  if (item.kind === "trade") {
    const s = item.spec;
    return (
      <RecordCard
        kind="trade"
        open={open}
        state={item.state}
        status={status}
        title={[
          tradeSymbol(s),
          tradeLabel(s, tr),
          s.action === "twap" && s.minutes && s.minutes + tr(" min", " 分钟"),
          s.notional && "≈ $" + s.notional,
        ]
          .filter(Boolean)
          .join(" · ")}
      >
        {tradeReceipt(item, tr)}
      </RecordCard>
    );
  }
  const { kind, spec: s } = item;
  const category =
    kind === "strategy" || kind === "idea"
      ? kind
      : monitorPage(item) === "tracking"
        ? "tracking"
        : "signal";
  const title =
    itemName(item) +
    (kind === "alert" && s.basis === "utc_open" ? tr(" vs UTC open", " · 较 UTC 开盘") : "");
  const label = signalLabel(item, title);
  return (
    <>
      <RecordCard
        kind={category}
        title={label.title}
        status={status}
        state={item.state}
        open={open}
      >
        {label.market && (
          <span title={label.symbol}>
            {label.market}
            {category === "tracking" || item.error ? " · " : ""}
          </span>
        )}
        {category === "tracking" ? (
          <>
            {!label.market && "Testnet · "}
            {s.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")} ${s.usd}{" "}
            {s.reduce && tr("· Reduce only", "· 仅减仓")}
          </>
        ) : kind === "strategy" ? (
          (reviewBlock(s, address, tr, agentId) ??
          (s.executionMode === "simulation"
            ? tr("Local simulation", "本地模拟")
            : s.executionMode === "testnet" && s.account
              ? tr("Testnet · Automatic orders", "Testnet · 自动下单")
              : tr("Observation only", "仅观察")))
        ) : (
          item.error
        )}
      </RecordCard>
      {link.operation === "delete" && <MonitorActions item={item} chat />}
    </>
  );
}

export function PublicationAccount({ spec }: { spec?: WorkItem["spec"] }) {
  const tr = useText(),
    { address, signing, loading, offline, agentId } = useOps();
  if (spec?.executionMode === "simulation") return null;
  const blocked = spec && reviewBlock(spec, address, tr, agentId);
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
          <AccessLink need="signing" />
          {blocked && <p role="alert">{blocked}</p>}
        </>
      )}
    </>
  );
}

export function ForwardForm({
  trial,
  publication,
  edit,
  done,
}: {
  trial: Trial;
  publication: Publication;
  edit: () => void;
  done: () => void;
}) {
  const tr = useText(),
    { items, enabled, loading, offline, address, signing, agentId } = useOps(),
    { executionMode: mode, capital, usd } = publication,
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
  const blocked = preview && reviewBlock(preview.spec, address, tr, agentId);
  const stale =
    preview &&
    items.some(
      (item) =>
        item.id === preview.id && (item.state !== "draft" || item.revision !== preview.revision),
    );
  return (
    <div className="publication-review">
      <strong>
        {tr("Publication review", "发布复核")} · {p.symbol}
      </strong>
      {(preview || mode === "testnet") && <PublicationAccount spec={preview?.spec} />}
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
              onClick={() => {
                setPreview(undefined);
                edit();
              }}
            >
              {blocked || stale ? tr("Review again", "重新复核") : tr("Edit settings", "修改参数")}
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
                cannotActivate(preview, address, signing, agentId) ||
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
                        (changedAgent(started.spec, preview.spec.agentId) ||
                          started.spec.account !== preview.spec.account ||
                          started.spec.amount !== preview.spec.amount ||
                          started.spec.capital !== preview.spec.capital))
                    )
                      throw new ApiError(409, "");
                    setPublished(started);
                    done();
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
        <div className="actions">
          <button type="button" className="subtle" disabled={busy} onClick={edit}>
            {tr("Edit settings", "修改参数")}
          </button>
          <button
            type="button"
            className="primary"
            disabled={busy || loading || offline || (mode === "testnet" && (!address || !signing))}
            onClick={() =>
              void act(async () => {
                const item = await prepare<WorkItem>({
                  kind: "publish",
                  target: trial.id,
                  ...publication,
                });
                if (
                  item.kind !== "strategy" ||
                  item.state !== "draft" ||
                  item.source_id !== trial.id ||
                  item.spec.executionMode !== mode ||
                  item.spec.symbol !== p.symbol ||
                  item.spec.condition !== p.condition ||
                  item.spec.side !== (p.side ?? "long") ||
                  item.spec.crossing !== p.crossing ||
                  item.spec.days !== p.days ||
                  item.spec.hold !== p.hold ||
                  item.spec.amount !== usd ||
                  item.spec.capital !== capital ||
                  (mode === "testnet" && cannotActivate(item, address, signing, agentId))
                )
                  throw new ApiError(
                    409,
                    tr(
                      "The returned plan does not match your choices. Check market support and review again.",
                      "返回计划与选择不符，请检查市场支持并重新复核。",
                    ),
                  );
                setPreview(item);
              })
            }
          >
            {tr("Prepare publication", "准备发布")}
          </button>
        </div>
      )}
      {error && <small role="alert">{error}</small>}
    </div>
  );
}
