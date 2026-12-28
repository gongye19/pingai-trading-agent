import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  ArrowDownToLine,
  ArrowLeftRight,
  ArrowUpFromLine,
  ChevronDown,
  ExternalLink,
  Layers3,
  ShieldCheck,
  Vault,
  Vote,
} from "lucide-react";
import { type AccountReader } from "../../lib/accounts/account-snapshot";
import {
  balancePortion,
  validIntent,
  type Intent,
  type Mode,
  type Review,
} from "../../lib/accounts/account-intent";
import { address, sameAddress, WalletError } from "../../lib/accounts/browser-wallet";
import {
  confirm,
  getLatest,
  inspect,
  prepare,
  signReview,
  type Details,
  type Latest,
  type Section,
  type VaultInfo,
} from "../../lib/accounts/account-controls";
import { ApiError, research } from "../../lib/api/research";
import type { Balance } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { Sheet } from "../workspace/panels";
import { AgentAccess } from "./agent-access";
import "./account-controls.css";

type Tr = ReturnType<typeof useText>;
type Page = Section | "deposit" | "agents";
const short = (s: string) => s.slice(0, 6) + "…" + s.slice(-4);
const site = "https://app.hyperliquid-testnet.xyz/";
function Official({ path, label }: { path: string; label: string }) {
  return (
    <a className="owner-link" href={site + path} target="_blank" rel="noopener noreferrer">
      {label}
      <ExternalLink size={14} />
    </a>
  );
}
function modeName(mode: string, tr: Tr) {
  return mode === "portfolioMargin"
    ? tr("Portfolio margin", "组合保证金")
    : mode === "unifiedAccount"
      ? tr("Unified account", "统一账户")
      : mode === "disabled"
        ? tr("Standard", "标准账户")
        : mode;
}
function describe(intent: Intent, tr: Tr) {
  if (intent.kind === "mode") return modeName(intent.mode, tr);
  if (intent.kind === "withdraw")
    return tr("Testnet withdrawal", "Testnet 提现") + " · " + intent.amount + " USDC";
  if (intent.kind === "stake" || intent.kind === "unstake")
    return (
      (intent.kind === "stake"
        ? tr("Spot → Staking", "现货 → 质押余额")
        : tr("Staking → Spot", "质押余额 → 现货")) +
      " · " +
      intent.amount +
      " HYPE"
    );
  if ("validator" in intent)
    return (
      (intent.kind === "delegate" ? tr("Delegate", "委托") : tr("Undelegate", "解委托")) +
      " · " +
      intent.amount +
      " HYPE"
    );
  return (
    (intent.kind === "toPerp"
      ? tr("Spot → Perps", "现货 → 合约")
      : tr("Perps → Spot", "合约 → 现货")) +
    " · " +
    intent.amount +
    " USDC"
  );
}
function explain(error: unknown, tr: Tr) {
  if (error instanceof WalletError) {
    if (error.issue === "missing")
      return tr(
        "Open this page in a browser with an injected wallet.",
        "请使用已安装钱包扩展的浏览器。",
      );
    if (error.issue === "chain" || error.issue === "unknownChain")
      return tr(
        "Switch your wallet to Arbitrum Sepolia (421614).",
        "请在钱包切换至 Arbitrum Sepolia（421614）。",
      );
    if (error.issue === "account" || error.issue === "changed")
      return tr("Check the connected wallet and network.", "请核对钱包地址及网络。");
  }
  if (error instanceof ApiError && error.status === 409)
    return tr(
      "Review unavailable. Refresh and check the account, available balance and lock period.",
      "无法复核。请刷新并检查账户、可用余额及锁定期。",
    );
  return tr("Request unavailable or cancelled. Review again.", "请求不可用或已取消，请重新复核。");
}

export function AccountControls({ reader }: { reader: AccountReader }) {
  const tr = useText();
  const [page, open] = useState<Page>();
  const snapshot = useSyncExternalStore(reader.subscribe, reader.current, reader.current);
  const pages = [
    ["deposit", ArrowDownToLine, tr("Deposit", "充值")],
    ["withdraw", ArrowUpFromLine, tr("Withdraw", "提现")],
    ["transfer", ArrowLeftRight, tr("Transfer", "划转")],
    ["vaults", Vault, tr("Vaults", "金库")],
    ["staking", Vote, tr("Staking", "质押")],
    ["mode", Layers3, tr("Margin mode", "保证金模式")],
    ["agents", ShieldCheck, "API Wallet"],
  ] as const;
  const owner = reader.address;
  if (snapshot.unverified) return null;
  return (
    <>
      <section
        className="owner-shortcuts"
        aria-label={tr("Testnet account actions", "Testnet 账户操作")}
      >
        <p>
          {tr(
            "Public addresses are read-only. Trading requires separate API Wallet authorization.",
            "公开地址仅供查看。交易需单独授权 API Wallet。",
          )}
        </p>
        <button className="owner-access" onClick={() => open("agents")}>
          <ShieldCheck size={16} />
          API Wallet
        </button>
        <details
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget))
              event.currentTarget.open = false;
          }}
          onKeyDown={(event) => {
            if (event.key !== "Escape" || !event.currentTarget.open) return;
            event.currentTarget.open = false;
            event.currentTarget.querySelector("summary")?.focus();
          }}
        >
          <summary>
            {tr("Account actions", "账户操作")}
            <span>{tr("Optional", "按需使用")}</span>
            <ChevronDown size={15} />
          </summary>
          <div>
            {pages.map(
              ([id, Icon, label]) =>
                id !== "agents" && (
                  <button
                    key={id}
                    onClick={(event) => {
                      const menu = event.currentTarget.closest("details");
                      if (menu) {
                        menu.open = false;
                        menu.querySelector("summary")?.focus();
                      }
                      open(id);
                    }}
                  >
                    <Icon size={16} />
                    {label}
                  </button>
                ),
            )}
          </div>
        </details>
      </section>
      {page && (
        <Sheet
          center
          title={pages.find(([id]) => (page === "funding" ? "staking" : page) === id)![2]}
          close={() => open(undefined)}
        >
          <div className="sheet-body owner-tools">
            <div className="owner-binding">
              <strong>Testnet</strong>
              <code>{owner}</code>
            </div>
            {page === "agents" ? (
              <AgentAccess owner={owner} />
            ) : page === "deposit" ? (
              <>
                <p>
                  {tr(
                    "Request mock USDC at the official faucet. Eligibility is checked by Hyperliquid.",
                    "前往官方水龙头领取模拟 USDC，领取资格由 Hyperliquid 核验。",
                  )}
                </p>
                <Official path="drip" label={tr("Open Testnet faucet", "打开 Testnet 水龙头")} />
              </>
            ) : page === "vaults" ? (
              <Vaults owner={owner} />
            ) : (
              <OwnerAction key={page + owner} section={page} reader={reader} open={open} />
            )}
          </div>
        </Sheet>
      )}
    </>
  );
}

function Vaults({ owner }: { owner: string }) {
  const tr = useText();
  const [addressText, setAddress] = useState("");
  const [current, setCurrent] = useState<Details["vaults"]>();
  const [failed, fail] = useState(false);
  const [detail, show] = useState<VaultInfo>();
  const [busy, load] = useState(false);
  const [error, warn] = useState(false);
  useEffect(() => {
    let live = true;
    inspect<Details>(owner, "vaults").then(
      (r) => {
        if (live) setCurrent(r.vaults);
      },
      () => {
        if (live) fail(true);
      },
    );
    return () => {
      live = false;
    };
  }, [owner]);
  async function lookup(vault: string) {
    if (!address(vault) || busy) return;
    setAddress(vault);
    load(true);
    warn(false);
    show(undefined);
    try {
      const result = await inspect<VaultInfo>(owner, "vault", vault);
      if (!sameAddress(result.address, vault)) throw new Error();
      show(result);
    } catch {
      warn(true);
    } finally {
      load(false);
    }
  }
  return (
    <>
      <p>
        {tr(
          "Review a vault, then deposit or withdraw on Hyperliquid Testnet. This app does not request blind signatures.",
          "核对金库后，在官方 Testnet 页面存入或退出。本应用不会要求盲签。",
        )}
      </p>
      {failed ? (
        <small>{tr("Unable to read your vaults.", "暂时无法读取已持有的金库。")}</small>
      ) : !current ? (
        <small>{tr("Loading…", "加载中…")}</small>
      ) : !current.length ? (
        <small>{tr("No vault holdings", "暂无金库份额")}</small>
      ) : (
        current.map((v) => (
          <button
            className="secondary"
            key={v.address}
            disabled={busy}
            onClick={() => void lookup(v.address)}
          >
            {short(v.address)} · {v.equity} USDC
          </button>
        ))
      )}
      <label>
        {tr("Vault address", "金库地址")}
        <input
          disabled={busy}
          placeholder="0x…"
          value={addressText}
          onChange={(e) => {
            setAddress(e.target.value.trim());
            show(undefined);
            warn(false);
          }}
        />
      </label>
      <button
        className="secondary"
        disabled={!address(addressText) || busy}
        onClick={() => void lookup(addressText)}
      >
        {tr("Check vault", "核对金库")}
      </button>
      {error && <p role="alert">{tr("Vault could not be verified.", "无法核实该金库。")}</p>}
      {detail && (
        <div className="owner-review">
          <strong>{detail.name}</strong>
          <code>{detail.address}</code>
          {detail.lockedUntil && detail.lockedUntil > Date.now() && (
            <small>
              {tr("Locked until ", "锁定至 ")}
              {new Date(detail.lockedUntil).toLocaleString()}
            </small>
          )}
          {(detail.closed || detail.allowDeposits === false) && (
            <small>{tr("Deposits closed", "已停止存入")}</small>
          )}
          <Official
            path={"vaults/" + detail.address}
            label={tr("Open this Testnet vault", "打开该测试网金库")}
          />
        </div>
      )}
      <Official path="vaults" label={tr("Explore Testnet vaults", "浏览 Testnet 金库")} />
    </>
  );
}

function OwnerAction({
  reader,
  section,
  open,
}: {
  open: (page: Page) => void;
  reader: AccountReader;
  section: Exclude<Section, "vaults">;
}) {
  const tr = useText(),
    owner = reader.address;
  const [details, set] = useState<Details>();
  const [latest, last] = useState<Latest | null>();
  const [error, fail] = useState("");
  const [amount, change] = useState("");
  const [reverse, flip] = useState(false);
  const [mode, selectMode] = useState<Mode>("portfolioMargin");
  const [validator, choose] = useState("");
  const [busy, wait] = useState(false);
  const [count, reload] = useState(0);
  const [review, show] = useState<{ draft: Review; intent: Intent }>();
  const lock = useRef(false),
    alive = useRef(true);
  const current = () => alive.current && !reader.current().unverified;
  useEffect(() => {
    let active = true;
    alive.current = true;
    set(undefined);
    last(undefined);
    fail("");
    show(undefined);
    getLatest(owner).then(
      (r) => {
        if (active) last(r);
      },
      () => {
        if (active) fail(tr("Unable to verify prior requests.", "无法确认上次请求状态。"));
      },
    );
    inspect<Details>(owner, section).then(
      (r) => {
        if (active) set(r);
      },
      () => {
        if (active)
          fail(
            tr(
              "Unable to load current Testnet balances or settings.",
              "无法读取当前测试网余额或设置。",
            ),
          );
      },
    );
    return () => {
      active = false;
      alive.current = false;
    };
  }, [owner, count, section]);
  useEffect(() => {
    if (!review) return;
    const timer = setTimeout(
      () => {
        show(undefined);
        fail(tr("Review expired. Please start again.", "复核已过期，请重新发起。"));
      },
      Math.max(0, Date.parse(review.draft.expiresAt) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [review]);
  const pending = latest?.state === "submitting" || latest?.state === "unknown";
  const intent: Intent =
    section === "withdraw"
      ? { kind: "withdraw", amount }
      : section === "funding"
        ? { kind: reverse ? "unstake" : "stake", amount }
        : section === "transfer"
          ? { kind: reverse ? "toPerp" : "toSpot", amount }
          : section === "staking"
            ? { kind: reverse ? "undelegate" : "delegate", validator, amount }
            : { kind: "mode", mode };
  async function handle() {
    if (lock.current || !current() || pending || !details || latest === undefined) return;
    lock.current = true;
    wait(true);
    fail("");
    let sent = false;
    try {
      if (!review) {
        const draft = await prepare(owner, intent, current);
        if (current()) show({ draft, intent });
        return;
      }
      const credentials = await signReview(owner, review.draft, review.intent, current);
      if (!current()) return;
      sent = true;
      const state = await confirm(owner, credentials);
      last({ id: review.draft.id, state, intent: review.intent, nonce: review.draft.nonce });
      show(undefined);
      change("");
      set(undefined);
      if (state === "accepted") void reader.refresh(() => research<Balance>("account"));
    } catch (e) {
      if (sent && review) {
        last({
          id: review.draft.id,
          state: "unknown",
          intent: review.intent,
          nonce: review.draft.nonce,
        });
        set(undefined);
      } else fail(explain(e, tr));
      show(undefined);
    } finally {
      lock.current = false;
      wait(false);
    }
  }
  const positions = details?.positions ?? [];
  const lockedUntil = positions.find((v) => v.validator === validator)?.lockedUntil;
  const available =
    section === "withdraw"
      ? details?.perp
      : section === "funding"
        ? reverse
          ? details?.available
          : details?.spot
        : section === "transfer"
          ? reverse
            ? details?.spot
            : details?.perp
          : reverse
            ? positions.find((v) => v.validator === validator)?.amount
            : details?.available;
  const valid =
    validIntent(intent) &&
    (section === "mode"
      ? details?.mode !== mode
      : Number(amount) + (section === "withdraw" ? 1 : 0) <= Number(available) &&
        !(section === "staking" && reverse && lockedUntil && lockedUntil > Date.now()));
  return (
    <>
      {(section === "staking" || section === "funding") && !review && !pending && (
        <div className="owner-tabs">
          <button
            className="secondary"
            disabled={busy}
            aria-pressed={section === "staking"}
            onClick={() => open("staking")}
          >
            {tr("Delegate", "委托管理")}
          </button>
          <button
            className="secondary"
            disabled={busy}
            aria-pressed={section === "funding"}
            onClick={() => open("funding")}
          >
            {tr("Staking balance", "质押余额")}
          </button>
        </div>
      )}
      {latest && (
        <div className="owner-review" role="status">
          <strong>{describe(latest.intent, tr)}</strong>
          <small>{new Date(latest.nonce).toLocaleString()}</small>
          {pending ? (
            <>
              <p role="alert">
                {tr(
                  "Result unknown. Check Testnet before taking further action. Do not resubmit.",
                  "结果待核实，请前往 Testnet 核对，不要重复提交。",
                )}
              </p>
              <Official path="portfolio" label={tr("Check Testnet", "核对 Testnet")} />
            </>
          ) : latest.state === "accepted" ? (
            tr(
              "Testnet accepted the last request. Refresh to verify.",
              "Testnet 已受理上次请求，请刷新核对。",
            )
          ) : (
            tr("Last request was rejected.", "上次请求已被拒绝。")
          )}
        </div>
      )}
      {!review && details && !pending && (
        <>
          {section === "mode" ? (
            <>
              <small>
                {tr("Current mode", "当前模式")} · {modeName(details.mode ?? "", tr)}
              </small>
              <label>
                {tr("New mode", "新模式")}
                <select
                  value={mode}
                  disabled={busy}
                  onChange={(e) => selectMode(e.target.value as Mode)}
                >
                  {(["portfolioMargin", "unifiedAccount", "disabled"] as const).map((m) => (
                    <option key={m} value={m}>
                      {modeName(m, tr)}
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : (
            <>
              {section !== "withdraw" && (
                <label>
                  {tr("Direction", "方向")}
                  <select
                    disabled={busy}
                    value={reverse ? "back" : "forward"}
                    onChange={(e) => {
                      flip(e.target.value === "back");
                      choose("");
                      change("");
                    }}
                  >
                    <option value="forward">
                      {section === "transfer"
                        ? tr("Perps → Spot", "合约 → 现货")
                        : section === "funding"
                          ? tr("Spot → Staking", "现货 → 质押余额")
                          : tr("Delegate", "委托")}
                    </option>
                    <option value="back">
                      {section === "transfer"
                        ? tr("Spot → Perps", "现货 → 合约")
                        : section === "funding"
                          ? tr("Staking → Spot", "质押余额 → 现货")
                          : tr("Undelegate", "解委托")}
                    </option>
                  </select>
                </label>
              )}
              {section === "staking" && (
                <>
                  <label>
                    {tr("Validator", "验证节点")}
                    <select
                      disabled={busy}
                      value={validator}
                      onChange={(e) => choose(e.target.value)}
                    >
                      <option value="">{tr("Select validator", "选择节点")}</option>
                      {(reverse ? positions : (details.validators ?? [])).map((v) => (
                        <option key={v.validator} value={v.validator}>
                          {"name" in v ? String(v.name) : ""} {short(v.validator)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {validator && <code>{validator}</code>}
                  {reverse && !!lockedUntil && lockedUntil > Date.now() && (
                    <small>
                      {tr("Locked until ", "锁定至 ")}
                      {new Date(lockedUntil).toLocaleString()}
                    </small>
                  )}
                </>
              )}
              <label>
                {tr("Amount", "数量")} ·{" "}
                {section === "transfer" || section === "withdraw" ? "USDC" : "HYPE"}
                <input
                  disabled={busy}
                  inputMode="decimal"
                  value={amount}
                  placeholder="0.00"
                  onChange={(e) => change(e.target.value.trim())}
                />
              </label>
              <div className="owner-portions">
                <span>
                  {tr("Available", "可用")} · {available ?? "—"}{" "}
                  {section === "transfer" || section === "withdraw" ? "USDC" : "HYPE"}
                </span>
                {([25, 50, 75] as const).map((percent) => {
                  const value = balancePortion(available, intent.kind, percent);
                  return (
                    <button
                      type="button"
                      key={percent}
                      disabled={busy || !value}
                      title={value}
                      onClick={() => value && change(value)}
                    >
                      {percent}%
                    </button>
                  );
                })}
              </div>
            </>
          )}
          <button
            className="primary"
            disabled={!valid || busy || latest === undefined}
            onClick={() => void handle()}
          >
            {tr("Review request", "复核请求")}
          </button>
        </>
      )}
      {section === "withdraw" && !pending && (
        <>
          <p>
            {tr(
              "Testnet mock USDC to this wallet only. Enter more than 1 USDC and leave 1 USDC available for fees. Verify settlement separately.",
              "仅向本钱包提取测试网模拟 USDC。输入金额须大于 1 USDC，并额外保留 1 USDC 作为费用预留。到账请另行核实。",
            )}
          </p>
          <Official path="portfolio" label={tr("Open Testnet portfolio", "打开 Testnet 资产页")} />
        </>
      )}
      {section === "funding" && reverse && (
        <p>
          {tr(
            "Withdrawals from staking pass through a seven-day queue before reaching spot.",
            "退出质押需排队七天后转回现货。",
          )}
        </p>
      )}
      {review && (
        <>
          <div className="owner-review">
            <small>{tr("Action", "操作")}</small>
            <strong>{describe(review.intent, tr)}</strong>
            {review.intent.kind === "withdraw" && (
              <>
                <small>{tr("Recipient · your own wallet", "收款地址 · 本人钱包")}</small>
                <code>{owner.toLowerCase()}</code>
              </>
            )}
            {"validator" in review.intent && <code>{review.intent.validator}</code>}
            <small>Arbitrum Sepolia · 421614 · Hyperliquid Testnet</small>
          </div>
          <p>
            {tr(
              "Sign this request with the connected account. No private key is needed.",
              "请使用已连接的本人钱包签署这一次请求，无需提供私钥。",
            )}
          </p>
          <button className="primary" disabled={busy} onClick={() => void handle()}>
            {tr("Sign and submit", "签名并提交")}
          </button>
          <button className="secondary" disabled={busy} onClick={() => show(undefined)}>
            {tr("Back", "返回")}
          </button>
        </>
      )}
      {section === "mode" && (
        <p>
          {tr(
            "This changes collateral and liquidation rules for the whole account. Availability depends on Testnet.",
            "这会变更整个账户的抵押和清算规则，能否切换由 Testnet 判定。",
          )}
        </p>
      )}
      {(section === "staking" || section === "funding") && (
        <>
          {section === "staking" && (
            <p>
              {tr(
                "Delegation locks stake for one day. Undelegating returns it to your staking balance.",
                "委托有一天锁定期。解委托后资产回到质押余额。",
              )}
            </p>
          )}
          <Official
            path="staking"
            label={tr("Manage Testnet staking balance", "管理 Testnet 质押余额")}
          />
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {busy && <small role="status">{tr("Waiting for verification…", "等待核验…")}</small>}
      {!review && (
        <button className="secondary" disabled={busy} onClick={() => reload((n) => n + 1)}>
          {tr("Refresh", "刷新")}
        </button>
      )}
    </>
  );
}
