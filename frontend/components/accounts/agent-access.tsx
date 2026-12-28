import { useContext, useEffect, useRef, useState } from "react";
import { RefreshCw, ShieldCheck, Wallet } from "lucide-react";
import { ApiError } from "../../lib/api/research";
import {
  bindAddress,
  confirmAgent,
  disableAgent,
  prepareAgent,
  readAgent,
  type AgentStatus,
} from "../../lib/accounts/agent-access";
import {
  checkSigner,
  prepareNetwork,
  connectBrowser,
  provider,
  sameAddress,
  signAgent,
  watchWallet,
  WalletError,
  type Challenge,
  type WalletSession,
} from "../../lib/accounts/browser-wallet";
import { useOps } from "../operations/operations";
import { IdentityContext } from "../knowledge/memory";
import { useText } from "../shared/language";
import "./agent-access.css";

type Translate = ReturnType<typeof useText>;
function explain(error: unknown, tr: Translate) {
  if (error instanceof WalletError) {
    const messages = {
      missing: tr(
        "Open this page in a browser with a compatible wallet.",
        "请在安装了兼容钱包的浏览器中打开本页。",
      ),
      account: tr(
        "Select the connected main account in your wallet.",
        "请在钱包中选择已连接的主账户。",
      ),
      unknownChain: tr(
        "Enable test networks in your wallet and add Arbitrum Sepolia (421614), then try again.",
        "请在钱包中开启测试网络并添加 Arbitrum Sepolia（421614），然后重试。",
      ),
      chain: tr(
        "Could not switch networks. Enable test networks and select Arbitrum Sepolia (421614) in your wallet.",
        "切换未完成。请在钱包中开启测试网络，选择 Arbitrum Sepolia（421614）后重试。",
      ),
      changed: tr(
        "Wallet changed or disconnected. Review again.",
        "钱包已切换或断开，请重新复核。",
      ),
      expired: tr(
        "This authorization expired. Check its status before preparing another.",
        "本次授权已过期，请先核对状态再重新准备。",
      ),
      timeout: tr(
        "Wallet timed out. Close the previous prompt before trying again.",
        "钱包响应超时，请先关闭之前的请求。",
      ),
      cancelled: tr("Wallet request declined.", "已拒绝钱包请求。"),
      invalid: tr(
        "Could not verify the Testnet authorization. Refresh its status.",
        "无法核实测试网授权，请刷新状态。",
      ),
      signature: tr("Invalid signature. Nothing was submitted.", "签名格式不正确，未提交。"),
      unavailable: tr(
        "Wallet unavailable. Check the extension and its permissions.",
        "钱包不可用，请检查扩展和权限。",
      ),
    };
    return messages[error.issue];
  }
  if (error instanceof ApiError) {
    switch (error.status) {
      case 401:
        return tr("Session expired. Reload before continuing.", "会话过期，请重新加载。");
      case 403:
        return tr("Access denied.", "访问被拒绝。");
      case 404:
        return tr(
          "This authorization is unavailable to this workspace.",
          "当前工作区无法访问此授权。",
        );
      case 409:
        return tr(
          "Account or authorization changed, expired or already used. Refresh first.",
          "账户或授权已变更、过期或使用过，请先刷新。",
        );
      case 422:
        return tr(
          "Address or signature rejected. Check your account.",
          "地址或签名未通过校验，请核对账户。",
        );
      case 429:
        return tr("Request limit reached. Try later.", "已达请求限额，请稍后再试。");
      case 503:
        return tr(
          "Signing configuration or verification unavailable. Check status before continuing.",
          "签名配置或核验服务不可用，请先核对状态。",
        );
    }
  }
  return tr("Result unverified. Refresh before continuing.", "结果未核实，请先刷新。");
}

function browserSession(alive: () => boolean) {
  const wallet = provider();
  if (!wallet) throw new WalletError("missing");
  return { wallet, current: () => alive() && provider() === wallet };
}

export function ReadOnlyConnection() {
  const tr = useText(),
    { refresh } = useOps();
  const [error, fail] = useState(""),
    [phase, setPhase] = useState<"wallet" | "binding">();
  const busy = !!phase;
  const locked = useRef(false),
    alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  async function connect(value?: string) {
    if (locked.current) return;
    locked.current = true;
    setPhase(value === undefined ? "wallet" : "binding");
    fail("");
    let bindingStarted = false;
    try {
      const selected = value ?? (await connectBrowser(browserSession(() => alive.current)));
      if (!alive.current) return;
      setPhase("binding");
      bindingStarted = true;
      await bindAddress(selected);
    } catch (e) {
      fail(e instanceof WalletError && e.issue === "timeout"
        ? tr(
            "Your wallet did not respond within 60 seconds. Close the pending request in the extension and retry, or paste your public address. Read-only access needs no signature.",
            "钱包 60 秒内未响应。请关闭钱包扩展里的待处理请求后重试，或手动粘贴主账户公开地址。只读连接无需签名。",
          )
        : explain(e, tr));
    } finally {
      if (bindingStarted) await refresh();
      locked.current = false;
      setPhase(undefined);
    }
  }
  return (
    <>
      <p>
        {tr(
          "Connect your Hyperliquid Testnet main account to view balances, positions and orders. This does not enable signing.",
          "连接 Hyperliquid Testnet 主账户即可查看余额、持仓和订单。只读连接不会启用签名。",
        )}
      </p>
      <div>
        <button type="button" className="secondary" disabled={busy} onClick={() => void connect()}>
          <Wallet size={16} />
          {tr("Connect browser wallet · Read only", "连接浏览器钱包 · 只读")}
        </button>
      </div>
      <form
        className="op-fields"
        onSubmit={(e) => {
          e.preventDefault();
          void connect(String(new FormData(e.currentTarget).get("address")).trim());
        }}
      >
        <label>
          {tr("Or enter your main account public address", "或输入主账户公开地址")}
          <input
            name="address"
            autoComplete="off"
            spellCheck={false}
            required
            pattern="0x[0-9a-fA-F]{40}"
            placeholder="0x…"
          />
        </label>
        <button className="primary" disabled={busy}>
          {tr("Connect read-only", "只读连接")}
        </button>
      </form>
      {busy && (
        <small role="status">
          {phase === "wallet"
            ? tr(
                "Open your wallet extension and select your main account. No signature is needed.",
                "请打开钱包扩展，选择主账户。只读连接无需签名。",
              )
            : tr("Connecting…", "正在连接…")}
        </small>
      )}
      {error && <p role="alert">{error}</p>}
    </>
  );
}

// A soft break keeps the address a single copyable string on small screens.
function WalletAddress({ value }: { value: string }) {
  return (
    <code className="wallet-address">
      {value.slice(0, 21)}
      <wbr />
      {value.slice(21)}
    </code>
  );
}

type Review = { draft: Challenge; session: WalletSession };
type Action = "refresh" | "prepare" | "sign" | "disable" | "disconnect";

export function AgentAccess({ owner }: { owner: string }) {
  const tr = useText(),
    { refresh, forgetAccount, signing } = useOps();
  const { publicSite } = useContext(IdentityContext);
  const [status, setStatus] = useState<AgentStatus>();
  const [review, setReview] = useState<Review>();
  const [busy, setBusy] = useState<Action>();
  const [confirmation, confirm] = useState<"disable" | "disconnect">();
  const [error, fail] = useState("");
  const locked = useRef(false),
    alive = useRef(true),
    epoch = useRef(0);
  const unwatch = useRef<() => void>(() => {});
  function clearReview() {
    epoch.current++;
    unwatch.current();
    unwatch.current = () => {};
    setReview(undefined);
  }
  useEffect(() => {
    alive.current = true;
    let cancelled = false;
    readAgent(owner).then(
      (s) => {
        if (!cancelled) setStatus(s);
      },
      (e) => {
        if (!cancelled) fail(explain(e, tr));
      },
    );
    return () => {
      cancelled = true;
      alive.current = false;
      epoch.current++;
      unwatch.current();
    };
  }, [owner]);
  useEffect(() => {
    if (!review) return;
    const timer = setTimeout(
      () => {
        clearReview();
        fail(explain(new WalletError("expired"), tr));
      },
      Math.max(0, Date.parse(review.draft.expiresAt) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [review]);

  async function run(action: Action) {
    if (locked.current) return;
    locked.current = true;
    setBusy(action);
    fail("");
    confirm(undefined);
    let mustCheck = false;
    try {
      if (action === "refresh") {
        clearReview();
        setStatus(await readAgent(owner));
      } else if (action === "prepare") {
        clearReview();
        const version = epoch.current;
        const session = browserSession(() => alive.current && epoch.current === version);
        await prepareNetwork(session, owner);
        unwatch.current = watchWallet(session.wallet, () => {
          clearReview();
          fail(explain(new WalletError("changed"), tr));
        });
        await checkSigner(session, owner);
        mustCheck = true;
        const draft = await prepareAgent(owner);
        await checkSigner(session, owner);
        if (!session.current()) throw new WalletError("changed");
        setReview({ draft, session });
        setStatus({
          id: draft.id,
          state: "pending",
          address: owner,
          manual: false,
          available: true,
          agentAddress: draft.agentAddress,
          agentName: draft.typedData.message.agentName,
          expiresAt: draft.expiresAt,
        });
      } else if (action === "sign" && review) {
        const { draft, session } = review;
        mustCheck = true;
        const current = await readAgent(owner);
        if (
          current.id !== draft.id ||
          current.state !== "pending" ||
          current.manual ||
          !current.available ||
          current.agentName !== draft.typedData.message.agentName ||
          !sameAddress(current.agentAddress, draft.agentAddress)
        )
          throw new WalletError("invalid");
        mustCheck = false;
        const proof = await signAgent(session, owner, draft);
        if (!session.current()) throw new WalletError("changed");
        clearReview();
        mustCheck = true;
        const result = await confirmAgent(owner, proof);
        if (
          result.state === "active" &&
          (!sameAddress(result.agentAddress, draft.agentAddress) ||
            result.agentName !== draft.typedData.message.agentName)
        )
          throw new WalletError("invalid");
        setStatus(result);
      } else if (action === "disable") {
        clearReview();
        mustCheck = true;
        setStatus(await disableAgent(owner, status?.id));
      } else if (action === "disconnect") {
        clearReview();
        mustCheck = true;
        await bindAddress(null);
        forgetAccount();
      }
    } catch (e) {
      clearReview();
      if (mustCheck || action === "refresh") setStatus(undefined);
      fail(explain(e, tr));
    } finally {
      if (action !== "prepare" || mustCheck) await refresh();
      locked.current = false;
      setBusy(undefined);
    }
  }

  const state = status?.state;
  const pending = state === "pending",
    active = state === "active",
    uncertain = state === "unknown";
  const canDisconnect = !!status && !pending && !active && !uncertain;
  const labels = {
    active: tr("Authorized", "已授权"),
    pending: tr("Pending", "待授权"),
    unknown: tr("Unverified", "结果待核实"),
    revoked: tr("Revoked", "已撤销"),
    disabled: tr("Disabled", "未启用"),
  };
  const loading = !status && !error && !busy;
  return (
    <>
      <div className="line">
        <b>
          {uncertain || !status
            ? tr("Signing unverified", "签名状态待核实")
            : signing
              ? tr("Signing enabled", "签名已启用")
              : tr("Read only", "只读")}
        </b>
        {canDisconnect && (
          <button className="secondary" disabled={!!busy} onClick={() => confirm("disconnect")}>
            {tr("Disconnect", "断开连接")}
          </button>
        )}
      </div>
      <WalletAddress value={owner} />
      <section className="agent-panel" aria-busy={!!busy || loading}>
        <header className="line">
          <strong>
            <ShieldCheck size={16} /> Testnet API Wallet
          </strong>
          <button
            type="button"
            className="subtle"
            disabled={!!busy || loading}
            onClick={() => void run("refresh")}
          >
            <RefreshCw size={14} />
            {tr("Refresh status", "刷新状态")}
          </button>
        </header>
        {loading && <small role="status">{tr("Checking authorization…", "正在核对授权…")}</small>}
        {status && (
          <>
            <b>
              {status.manual
                ? tr("Manually managed signing", "手动配置签名")
                : labels[status.state]}
            </b>
            {status.agentAddress && (
              <div className="agent-identity">
                <span>{status.agentName}</span>
                <WalletAddress value={status.agentAddress} />
              </div>
            )}
            {status.expiresAt && (
              <small>
                {pending ? tr("Sign by", "签名截止") : tr("Expires", "有效期至")} ·{" "}
                <time dateTime={status.expiresAt}>
                  {new Date(status.expiresAt).toLocaleString()}
                </time>
              </small>
            )}
            {uncertain ? (
              <p role="status">
                {tr(
                  "The outcome is unknown. Do not sign again. Refresh status or disable the server key and check for an authorization on the official Testnet API page.",
                  "授权结果未知，请勿重复签名。可刷新状态，或停用服务端密钥并前往官方 Testnet API 页面核查授权。",
                )}
              </p>
            ) : status.manual ? (
              <p>
                {tr(
                  "Self-service authorization is unavailable while manual signing is configured.",
                  "手动配置生效期间，不能叠加自助授权。",
                )}
              </p>
            ) : active ? (
              <p>
                {tr(
                  "Approved automations can place Testnet orders without further prompts.",
                  "已批准的自动任务可在测试网下单，无需逐笔确认。",
                )}
              </p>
            ) : pending && !review ? (
              <p>
                {tr(
                  "Cancel this pending request before preparing a new one.",
                  "请先取消待授权请求，再重新准备。",
                )}
              </p>
            ) : !status.available ? (
              <p>
                {publicSite
                  ? tr(
                      "Self-service signing is unavailable. You can still use read-only access.",
                      "自助签名暂不可用，仍可使用只读连接。",
                    )
                  : tr(
                      "Self-service signing is not configured. Your local Testnet signing setup is unchanged.",
                      "尚未配置自助签名，原有本机测试网配置保持不变。",
                    )}
              </p>
            ) : null}
            {canDisconnect && status.available && !status.manual && !signing && (
              <>
                <p>
                  {tr(
                    "Choose the same account. If needed, your wallet will ask to switch to or add Arbitrum Sepolia (421614). Signing is a separate step.",
                    "请选择同一主账户。需要时钱包会请求切换或添加 Arbitrum Sepolia（421614）。复核后再单独签名。",
                  )}
                </p>
                <div>
                  <button
                    className="secondary"
                    disabled={!!busy}
                    onClick={() => void run("prepare")}
                  >
                    {busy === "prepare" ? tr("Check your wallet…", "请查看钱包…") : tr("Prepare authorization", "准备授权")}
                  </button>
                </div>
              </>
            )}
            {review && pending && (
              <div className="agent-review">
                <strong>{tr("Review Testnet delegation", "复核测试网委托")}</strong>
                <span>Hyperliquid Testnet · Arbitrum Sepolia (421614) · ApproveAgent</span>
                <span>{tr("Main account", "主账户")}</span>
                <WalletAddress value={owner} />
                <p>
                  {tr(
                    "Your signature authorizes the dedicated API Wallet above to trade on your behalf on Testnet. PingAI keeps its signing key on the server. It can place or cancel orders for approved actions, including automated orders. Signing here places no order.",
                    "签名将授权上方专用 API Wallet 代表你在测试网交易。PingAI 在服务端保管代理签名密钥，可为已批准的操作下单、撤单，包括自动下单。本次签名不会下单。",
                  )}
                </p>
                <p>
                  {tr(
                    "Disabling in PingAI deletes the server key. Revoke the agent separately on the official Testnet API page.",
                    "在 PingAI 停用会销毁服务端代理密钥。请另行前往官方 Testnet API 页面撤销授权。",
                  )}
                </p>
                <button className="primary" disabled={!!busy} onClick={() => void run("sign")}>
                  {tr("Sign Testnet authorization", "签署测试网授权")}
                </button>
              </div>
            )}
            {(pending || active || uncertain) && status.id && !status.manual && (
              <div>
                <button
                  className="secondary"
                  disabled={!!busy}
                  onClick={() => (pending ? void run("disable") : confirm("disable"))}
                >
                  {pending
                    ? tr("Cancel request", "取消授权请求")
                    : tr("Disable signing", "停用签名")}
                </button>
              </div>
            )}
          </>
        )}
        {confirmation && (
          <div className="agent-review">
            <p>
              {confirmation === "disable"
                ? tr(
                    "Delete the server’s API Wallet key? Open orders remain. Check the official Testnet API page and revoke this agent there if listed.",
                    "销毁服务端 API Wallet 密钥？已有挂单仍会保留。请另行前往官方 Testnet API 页面核查，若该代理仍在列表中，请手动撤权。",
                  )
                : tr(
                    "Disconnect the account? Open orders and exchange authorizations remain.",
                    "断开账户？交易所已有挂单和授权仍将保留。",
                  )}
            </p>
            <div className="actions start">
              <button className="secondary" disabled={!!busy} onClick={() => confirm(undefined)}>
                {tr("Cancel", "取消")}
              </button>
              <button className="primary" disabled={!!busy} onClick={() => void run(confirmation)}>
                {confirmation === "disable"
                  ? tr("Confirm disable", "确认停用")
                  : tr("Confirm disconnect", "确认断开")}
              </button>
            </div>
          </div>
        )}
        {busy && (
          <small role="status">
            {busy === "sign"
              ? tr("Confirm in your wallet. Checking the result…", "请在钱包中确认，等待核验结果…")
              : tr("Checking…", "正在核对…")}
          </small>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    </>
  );
}
