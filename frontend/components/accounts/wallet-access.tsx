import { validOrderTerms } from "../../lib/signals/conditional-order";
import { changedAgent } from "../../lib/accounts/execution";
import { useContext } from "react";
import { IdentityContext } from "../knowledge/memory";
import { ArrowUpRight, ChartNoAxesCombined, Eye, ShieldCheck } from "lucide-react";
import { useText } from "../shared/language";
import { useOps } from "../operations/operations";
import type { WorkItem } from "../../lib/api/operations";

export function automatic(item: WorkItem) {
  return (
    (item.kind === "alert" && !!item.spec.side) ||
    (item.kind === "strategy" && item.spec.executionMode === "testnet")
  );
}

export function cannotActivate(
  item: WorkItem,
  address: string | null | undefined,
  signing: boolean,
  agentId: string | null | undefined,
) {
  return (
    automatic(item) &&
    ((item.kind === "alert" && !validOrderTerms(item.spec)) ||
      !signing ||
      !address ||
      changedAgent(item.spec, agentId) ||
      item.spec.account?.toLowerCase() !== address.toLowerCase())
  );
}

export function AccessLink({ need }: { need: "address" | "signing" }) {
  const { address, signing, loading, offline, researchOnly } = useOps();
  const tr = useText();
  if (researchOnly || loading || offline || (address && (need === "address" || signing))) return null;
  return (
    <a
      className="wallet-link"
      href="#settings/connections"
      onClick={(e) => e.currentTarget.closest("dialog")?.requestClose()}
    >
      {address
        ? tr("Set up a Testnet API Wallet", "查看 Testnet API Wallet 授权步骤")
        : tr("Connect a public address", "连接公开地址")}
      <ArrowUpRight size={14} />
    </a>
  );
}

export function AccessGuide({ settings }: { settings: () => void }) {
  const tr = useText();
  const steps = [
    [
      ChartNoAxesCombined,
      tr("No wallet needed", "无需钱包"),
      tr(
        "Ask questions, research markets, schedule reports and alerts, test ideas, backtest and simulate strategies.",
        "直接提问、研究市场、订阅定时报告和价格提醒、验证想法、回测或本地模拟策略。",
      ),
    ],
    [
      Eye,
      tr("Read-only · Public address", "只读 · 公开地址"),
      tr(
        "Enter a public address or connect a browser wallet to view your Hyperliquid Testnet account.",
        "输入公开地址或连接浏览器钱包，查看 Hyperliquid Testnet 余额、持仓、委托和成交。",
      ),
    ],
    [
      ShieldCheck,
      tr("Trading · API Wallet", "交易 · API Wallet"),
      tr(
        "Orders, cancellations and automated trading require separate authorization and your approval.",
        "下单、撤单、带单提醒和自动策略还需单独授权，并由你确认执行。",
      ),
    ],
  ] as const;
  return (
    <section className="account-stats access-guide">
      <h3>{tr("Start with research", "从研究开始")}</h3>
      <div>
        {steps.map(([Icon, title, copy]) => (
          <div key={title}>
            <Icon size={19} />
            <strong>{title}</strong>
            <p>{copy}</p>
          </div>
        ))}
      </div>
      <footer>
        <a href="#ai" className="secondary">
          {tr("Open AI Workspace", "进入 AI 工作区")}
        </a>
        <button className="primary" onClick={settings}>
          {tr("Connect Hyperliquid", "连接 Hyperliquid")}
        </button>
      </footer>
    </section>
  );
}

export function SigningGuide() {
  const tr = useText();
  const { username, publicSite } = useContext(IdentityContext);
  return (
    <div className="signing-guide">
      <strong>{tr("Wallet safety", "钱包安全")}</strong>
      <small>
        {tr(
          "Never enter private keys or recovery phrases here or in chat. Use a dedicated Testnet account.",
          "请使用专用测试网账户，切勿在本页或聊天中输入私钥或助记词。",
        )}
      </small>
      {!username && (
        <small>
          {tr(
            "Your guest workspace uses a browser cookie. Clearing it or losing this session may prevent you from managing the API Wallet here.",
            "访客工作区依赖浏览器 Cookie。清除 Cookie 或丢失会话后，你可能无法在此管理 API Wallet。",
          )}
        </small>
      )}
      <small>
        {tr(
          "To revoke access, remove the matching agent by name and address on ",
          "如需撤权，请按名称和地址移除对应代理，前往 ",
        )}
        <a href="https://app.hyperliquid-testnet.xyz/API" target="_blank" rel="noopener noreferrer">
          Hyperliquid Testnet API <ArrowUpRight size={13} />
        </a>
      </small>
      {publicSite && (
        <small>
          {tr(
            "Research uses the site’s shared model. Upstream requests count toward workspace, IP and site limits each UTC day. A single question may use multiple requests.",
            "研究使用站点共享模型。每次上游请求计入工作区、IP 和全站的 UTC 日限额，一次提问可能产生多次请求。",
          )}
        </small>
      )}
    </div>
  );
}
