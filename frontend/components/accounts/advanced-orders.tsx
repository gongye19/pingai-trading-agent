import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ChevronDown, Layers, RefreshCw } from "lucide-react";
import type { AccountReader } from "../../lib/accounts/account-snapshot";
import { fillNotice, receiptState } from "../../lib/accounts/execution";
import {
  decidePlan,
  listPlans,
  planInput,
  previewPlan,
  sameBinding,
  type AdvancedPlan,
  type PlanKind,
} from "../../lib/api/advanced";
import { ApiError } from "../../lib/api/research";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import "./advanced-orders.css";

type Translate = ReturnType<typeof useText>;
const names: Record<PlanKind, [string, string]> = {
  iceberg: ["Iceberg", "冰山拆单"],
  trailing: ["Trailing stop", "跟踪止损"],
  multi_leg: ["Multi-leg", "多腿组合"],
  conditional: ["All conditions", "多条件触发"],
  copy: ["Copy trades", "跟单"],
} as const;

function risk(kind: PlanKind, tr: Translate) {
  switch (kind) {
    case "iceberg":
      return tr(
        "Timed limit IOC slices expire immediately if unfilled. Buys wait for price ≤ limit, sells for ≥ limit. Any incomplete slice stops the plan.",
        "定时提交限价 IOC，不挂单。买入等待价格 ≤ 限价，卖出等待价格 ≥ 限价。单片未全成即停止。",
      );
    case "trailing":
      return tr(
        "Reduce only. Sell after a drop from the observed high, or buy after a rise from the observed low. Sampling can miss a move.",
        "只减仓。自观测最高价回落时卖出平多，自观测最低价反弹时买入平空。轮询可能错过行情。",
      );
    case "multi_leg":
      return tr(
        "Legs run in order. If one fails, later legs stop. Earlier fills remain in your account.",
        "各腿按顺序执行。某一腿失败后，其余腿停止，已成交的仓位保留。",
      );
    case "conditional":
      return tr(
        "Submit once when all price conditions hold in the same check. Brief moves may be missed.",
        "同一次检查中全部价格条件满足时下单一次。短暂波动可能被错过。",
      );
    case "copy":
      return tr(
        "Copy matching public Open Long or Open Short fills from the last 60 seconds after approval, once per source order. Exits are excluded. Delays can cause missed entries.",
        "只跟随批准后最近 60 秒内同合约、同方向的公开开仓成交。每个源订单仅跟一次，不跟平仓。延迟可能导致漏单。",
      );
  }
}

function PlanForm({
  kind,
  disabled,
  preview,
}: {
  kind: PlanKind;
  disabled: boolean;
  preview: (spec: AdvancedPlan["spec"]) => void;
}) {
  const tr = useText();
  const [rows, setRows] = useState(2);
  const [invalid, setInvalid] = useState(false);
  const ticker = (name: string) => (
    <label>
      {tr("Perpetual", "永续合约")}
      <input
        required
        name={name}
        placeholder="ETH / xyz:NVDA"
        maxLength={40}
        autoCapitalize="off"
        pattern="\S+"
      />
    </label>
  );
  const price = (name: string) => (
    <input
      required
      type="number"
      inputMode="decimal"
      name={name}
      min="0.00000001"
      max="1000000000"
      step="0.00000001"
    />
  );
  return (
    <form
      autoComplete="off"
      onSubmit={(event) => {
        event.preventDefault();
        const spec = planInput(kind, new FormData(event.currentTarget));
        if (
          kind === "iceberg" &&
          spec.intervalSeconds! * (spec.count! - 1) >= spec.durationMinutes * 60
        ) {
          setInvalid(true);
          return;
        }
        setInvalid(false);
        preview(spec);
      }}
    >
      <fieldset disabled={disabled}>
        <p className="advanced-risk">{risk(kind, tr)}</p>
        {Array.from({ length: kind === "multi_leg" ? rows : 1 }, (_, i) => (
          <div className="advanced-fields" key={i}>
            {kind === "multi_leg" && (
              <strong>
                {tr("Leg", "第")} {i + 1}
                {tr("", " 腿")}
              </strong>
            )}
            {ticker("symbol")}
            <label>
              {tr("Action", "操作")}
              <select name={"action" + i} defaultValue="" required>
                <option value="" disabled>
                  {tr("Select side", "请选择方向")}
                </option>
                {kind !== "trailing" && (
                  <>
                    <option value="buy">{tr("Buy", "买入")}</option>
                    <option value="sell">{tr("Sell", "卖出")}</option>
                  </>
                )}
                {kind !== "copy" && (
                  <>
                    <option value="sell_reduce">{tr("Sell · reduce long", "卖出 · 只平多")}</option>
                    <option value="buy_reduce">{tr("Buy · reduce short", "买入 · 只平空")}</option>
                  </>
                )}
              </select>
            </label>
            <label>
              {tr("USD cap per order", "每笔委托上限（美元）")} · 11–100
              <input
                type="number"
                name={"usd" + i}
                required
                min="11"
                max="100"
                step="0.01"
                inputMode="decimal"
              />
            </label>
          </div>
        ))}
        {kind === "conditional" &&
          Array.from({ length: rows }, (_, i) => (
            <div className="advanced-fields" key={i}>
              <strong>
                {tr("Rule", "条件")} {i + 1}
              </strong>
              {ticker("asset")}
              <label>
                {tr("Price", "价格")}
                <select required name={"direction" + i} defaultValue="">
                  <option disabled value="">
                    {tr("Compare", "选择条件")}
                  </option>
                  <option value="above">≥ {tr("At least", "不低于")}</option>
                  <option value="below">≤ {tr("At most", "不高于")}</option>
                </select>
              </label>
              <label>
                {tr("Threshold · USD", "阈值 · 美元")}
                {price("price" + i)}
              </label>
            </div>
          ))}
        {(kind === "multi_leg" || kind === "conditional") && (
          <div className="line">
            <button
              type="button"
              className="secondary"
              disabled={rows >= 5}
              onClick={() => setRows(rows + 1)}
            >
              {kind === "multi_leg"
                ? tr("+ Add leg", "＋ 添加一腿")
                : tr("+ Add condition", "＋ 添加条件")}
            </button>
            <button
              type="button"
              className="subtle"
              disabled={rows <= 2}
              onClick={() => setRows(rows - 1)}
            >
              {tr("Remove last", "移除最后一行")}
            </button>
          </div>
        )}
        {kind === "copy" && (
          <label>
            {tr("Leader · public Testnet address only", "跟随对象 · 仅填写 Testnet 公开地址")}
            <input
              required
              name="leader"
              placeholder="0x…"
              pattern="0x[0-9a-fA-F]{40}"
              maxLength={42}
              autoCapitalize="off"
            />
          </label>
        )}
        <div className="advanced-fields">
          {kind === "iceberg" && (
            <>
              <label>
                {tr("Limit · USD", "限价 · 美元")}
                {price("limit")}
              </label>
              <label>
                {tr("Interval · sec", "间隔 · 秒")} · 10–3600
                <input
                  name="intervalSeconds"
                  required
                  type="number"
                  min="10"
                  max="3600"
                  defaultValue="60"
                />
              </label>
            </>
          )}
          {(kind === "iceberg" || kind === "copy") && (
            <label>
              {kind === "iceberg"
                ? tr("Slices · 2–10", "切片数 · 2–10")
                : tr("Max copies · 1–10", "最多跟单次数 · 1–10")}
              <input type="number" name="count" required min={kind === "copy" ? 1 : 2} max="10" />
            </label>
          )}
          {kind === "trailing" && (
            <label>
              {tr("Trail · 0.1–50%", "回撤或反弹 · 0.1–50%")}
              <input
                type="number"
                name="trailPct"
                inputMode="decimal"
                required
                min="0.1"
                max="50"
                step="0.01"
              />
            </label>
          )}
          <label>
            {tr("Duration · min", "有效期 · 分钟")} · 5–1440
            <input
              required
              type="number"
              name="durationMinutes"
              min="5"
              max="1440"
              defaultValue="60"
            />
          </label>
        </div>
        {invalid && (
          <p role="alert">
            {tr(
              "Allow time for every slice before expiry.",
              "请延长有效期，确保最后一片能在到期前提交。",
            )}
          </p>
        )}
        <div className="line">
          <small>
            {tr(
              "Use exact symbol case. Preview sends no orders.",
              "请区分合约大小写。预览不会送单。",
            )}
          </small>
          <button className="primary">{tr("Preview plan", "预览计划")}</button>
        </div>
      </fieldset>
    </form>
  );
}

function PlanCard({
  plan,
  canSign,
  disabled,
  decide,
}: {
  plan: AdvancedPlan;
  canSign: boolean;
  disabled: boolean;
  decide: (action: "confirm" | "cancel") => void;
}) {
  const tr = useText(),
    { trades, address, agentId } = useOps();
  const { spec: s, state } = plan;
  const review = state === "review";
  const active = state === "active";
  const expired = Date.parse(plan.expiresAt) <= Date.now();
  const matches = sameBinding(plan, { address: address ?? "", agentId: agentId ?? null });
  return (
    <article className="advanced-plan" data-state={state}>
      <div className="line">
        <strong>
          {tr(...names[s.kind])} · {tr("Budget", "委托预算")} {plan.budgetUsd} USD
        </strong>
        <b>
          {state === "executing"
            ? tr("Executing", "执行中")
            : state === "stopped"
              ? tr("Stopped", "已停止")
              : receiptState(state, tr)}
        </b>
      </div>
      <code>{plan.address}</code>
      {s.legs.map((leg, i) => (
        <p key={i}>
          {i + 1}. <b>{leg.symbol}</b> ·{" "}
          {leg.side === "buy" ? tr("Buy", "买入") : tr("Sell", "卖出")}
          {" · "}
          {leg.usd} USD
          {leg.reduce
            ? tr(" · Reduce only", " · 只减仓")
            : tr(" · May open or add", " · 可开仓或加仓")}
        </p>
      ))}
      {s.kind === "iceberg" && (
        <p>
          {s.count} {tr("slices", "片")} · {tr("Limit", "限价")} {s.limit} USD · ≥{" "}
          {s.intervalSeconds}s · ≈ {Number((s.legs[0].usd / s.limit!).toPrecision(6))}{" "}
          {s.legs[0].symbol}
          {tr(" per slice", " / 片")}{" "}
          {s.legs[0].side === "sell" &&
            tr(
              "(upper estimate, sized at the higher of mid or limit)",
              "（估算上限，按中间价与限价较高者计算）",
            )}
        </p>
      )}
      {s.kind === "trailing" && (
        <p>
          {tr("Trail", "跟踪幅度")} {s.trailPct}%{" "}
          {plan.anchor && " · " + tr("Reference", "参考价") + " " + plan.anchor}
        </p>
      )}
      {s.kind === "copy" && (
        <p>
          {tr("Leader", "跟随对象")} <code>{s.leader}</code> · {tr("Up to", "最多")} {s.count}{" "}
          {tr("copies", "次")}
        </p>
      )}
      {s.conditions?.map((c, i) => (
        <p key={i}>
          {i > 0 ? tr("AND", "且") : tr("If", "当")} {c.symbol}{" "}
          {c.direction === "above" ? "≥" : "≤"} {c.price} USD
        </p>
      ))}
      <p>
        {s.durationMinutes} {tr("min from approval", "分钟，自批准起")} ·{" "}
        {review ? tr("Approve by", "审批截止") : tr("Expiry", "到期时间")}{" "}
        {new Date(plan.expiresAt).toLocaleString()}
      </p>
      {review ? (
        <>
          <p className="advanced-risk">
            {risk(s.kind, tr)}{" "}
            {tr(
              "Approval allows automatic Testnet orders even after you close this page. Price improvement can change the filled value.",
              "批准后即使关闭页面也可自动向 Testnet 下单，价格改善可能改变成交金额。",
            )}
          </p>
          {(!matches || expired || !canSign) && (
            <p role="status">
              {expired
                ? tr("Review expired. Preview again.", "复核已过期，请重新预览。")
                : !matches
                  ? tr(
                      "Account or signer changed. Preview again.",
                      "账户或代理已变更，请重新预览。",
                    )
                  : tr(
                      "Verify the account and enable signing before approval.",
                      "批准前请核实账户并启用签名。",
                    )}
            </p>
          )}
        </>
      ) : (
        <>
          <p>
            {tr("Steps completed", "已完成步骤")} {plan.completed}/{plan.total} ·{" "}
            {tr("Check receipts for fills.", "成交以回执为准。")}
          </p>
          {plan.reason && (
            <p>
              {tr("Reason", "原因")} · {plan.reason}
            </p>
          )}
          {plan.tradeIds.map((id) => {
            const trade = trades.find((t) => t.id === id);
            return (
              <p key={id}>
                <code>{id}</code> ·{" "}
                {trade
                  ? receiptState(trade.state, tr) + " · " + fillNotice(trade.result, tr)
                  : tr("Check order history", "请核对历史订单")}
              </p>
            );
          })}
          {active && (
            <small>{tr("Stopping prevents future orders only.", "停止仅阻止后续送单。")}</small>
          )}
          {state === "executing" && (
            <small>{tr("Wait for the receipt before stopping.", "等待回执后再停止。")}</small>
          )}
        </>
      )}
      {(review || active) && (
        <div className="line">
          <button className="secondary" disabled={disabled} onClick={() => decide("cancel")}>
            {review ? tr("Reject", "拒绝") : tr("Stop plan", "停止计划")}
          </button>
          {review && (
            <button
              className="primary"
              disabled={disabled || expired || !matches || !canSign}
              onClick={() => decide("confirm")}
            >
              {tr("Approve Testnet orders", "批准 Testnet 自动下单")}
            </button>
          )}
        </div>
      )}
    </article>
  );
}

function Plans({ reader }: { reader: AccountReader }) {
  const tr = useText(),
    { offline, signing, agentId, refresh } = useOps();
  const snapshot = useSyncExternalStore(reader.subscribe, reader.current, reader.current);
  const [kind, setKind] = useState<PlanKind>("iceberg");
  const [plans, setPlans] = useState<AdvancedPlan[]>();
  const [failed, setFailed] = useState(false),
    [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [existing, setExisting] = useState(false);
  const lock = useRef(false);
  const version = useRef(0);
  const history = useRef<HTMLHeadingElement>(null);
  const focusPreview = useRef(false);
  useEffect(() => {
    if (!focusPreview.current || !history.current) return;
    focusPreview.current = false;
    history.current.focus({ preventScroll: true });
    history.current.scrollIntoView({
      block: "start",
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
    });
  }, [plans]);
  const binding = { address: reader.address, agentId: agentId ?? null };
  const reload = useCallback(async () => {
    if (lock.current || offline) return;
    const request = ++version.current;
    try {
      const latest = await listPlans();
      if (version.current === request) {
        setPlans(latest);
        setFailed(false);
      }
    } catch {
      if (version.current === request) setFailed(true);
    }
  }, [offline]);
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      await reload();
      if (!stopped) timer = setTimeout(() => void poll(), 10000);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
      version.current++;
    };
  }, [reload]);
  async function act(command: () => Promise<AdvancedPlan>, preview = false) {
    if (lock.current) return;
    lock.current = true;
    ++version.current;
    setBusy(true);
    setError("");
    setExisting(false);
    try {
      const result = await command();
      setExisting(preview && result.state !== "review");
      focusPreview.current = preview;
      setPlans((prev) => [result, ...(prev ?? []).filter((item) => item.id !== result.id)]);
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      const message =
        status === 409
          ? tr(
              "Plan or account changed. Check the latest list and preview again.",
              "计划或账户已变更，请核对最新列表并重新预览。",
            )
          : status === 403
            ? tr("Check Testnet signing access.", "请核对 Testnet 签名权限。")
            : status === 422
              ? tr("Check the markets, amounts and conditions.", "请检查市场、金额和条件。")
              : tr(
                  "Result unknown. Check the latest plans before retrying.",
                  "结果未知。请先核对最新计划，避免重复操作。",
                );
      setError(message + (e instanceof ApiError && e.detail ? " · " + e.detail : ""));
      setFailed(true);
      lock.current = false;
      await reload();
    } finally {
      lock.current = false;
      setBusy(false);
      void refresh();
    }
  }
  const disabled = busy || offline || failed || !plans;
  const verified = !!snapshot.data && !snapshot.failed && !snapshot.unverified;
  return (
    <div className="advanced-body">
      <label>
        {tr("Plan type", "计划类型")}
        <select value={kind} disabled={busy} onChange={(e) => setKind(e.target.value as PlanKind)}>
          {Object.entries(names).map(([k, name]) => (
            <option value={k} key={k}>
              {tr(...name)}
            </option>
          ))}
        </select>
      </label>
      {!verified && (
        <p role="status">
          {tr(
            "Verify the Testnet account to preview or approve.",
            "核实 Testnet 账户后才能预览或批准。",
          )}
        </p>
      )}
      <PlanForm
        key={kind}
        kind={kind}
        disabled={disabled || !verified}
        preview={(spec) => void act(() => previewPlan(spec, binding), true)}
      />
      <div className="line">
        <h3 ref={history} tabIndex={-1}>
          {tr("Testnet plans", "Testnet 计划")}
        </h3>
        <button className="subtle" disabled={offline || busy} onClick={() => void reload()}>
          <RefreshCw />
          {tr("Refresh", "刷新")}
        </button>
      </div>
      {existing && (
        <p role="status">
          {tr(
            "This plan is already running. No duplicate was created.",
            "相同计划已在运行，没有重复创建。",
          )}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {failed || offline ? (
        <p role="alert">
          {tr(
            "Unable to verify the latest plans. Refresh before acting.",
            "无法核实最新计划，请刷新后再操作。",
          )}
        </p>
      ) : busy || !plans ? (
        <p role="status">{tr("Checking…", "正在核实…")}</p>
      ) : (
        plans.length === 0 && <small>{tr("No plans yet.", "暂无计划。")}</small>
      )}
      {plans?.map((plan) => (
        <PlanCard
          key={plan.id}
          plan={plan}
          canSign={verified && signing}
          disabled={disabled}
          decide={(action) => void act(() => decidePlan(plan, action, binding))}
        />
      ))}
    </div>
  );
}

export function AdvancedOrders({ reader }: { reader: AccountReader }) {
  const tr = useText();
  const [open, setOpen] = useState(false);
  return (
    <section className="advanced-orders">
      <button className="line" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Layers size={17} />
        <strong>{tr("Advanced orders", "高级订单")}</strong>
        <small>{tr("Hyperliquid Testnet only", "仅 Hyperliquid Testnet")}</small>
        <ChevronDown size={16} />
      </button>
      {open && <Plans reader={reader} />}
    </section>
  );
}
