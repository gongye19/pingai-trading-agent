import { ArrowUpRight, ChartNoAxesCombined, Eye, ShieldCheck } from "lucide-react";
import { useText } from "./language";
import { useOps } from "./operations";
import type { WorkItem } from "../lib/operations";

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
) {
  return (
    automatic(item) &&
    (!signing ||
      !address ||
      (item.spec.account !== undefined &&
        item.spec.account?.toLowerCase() !== address.toLowerCase()))
  );
}

export function AccessLink({ need }: { need: "address" | "signing" }) {
  const { address, signing, loading, offline } = useOps();
  const tr = useText();
  if (loading || offline || (address && (need === "address" || signing))) return null;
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
        "View balances, positions, orders and fills with your Hyperliquid Testnet account address.",
        "填写 Hyperliquid Testnet 账户的公开地址，查看余额、持仓、委托和成交。",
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
  return (
    <div className="signing-guide">
      <strong>{tr("Optional · Enable Testnet trading", "可选 · 启用 Testnet 交易")}</strong>
      <ol>
        <li>
          {tr("Use the same account to authorize a dedicated API Wallet on ", "用同一账户在 ")}
          <a href="https://app.hyperliquid-testnet.xyz/API" target="_blank" rel="noreferrer">
            Hyperliquid Testnet <ArrowUpRight size={13} />
          </a>
          {tr(".", " 授权专用 API Wallet。")}
        </li>
        <li>
          {tr(
            "Configure that agent for this workspace on the PingAI server. Return here to check the signing status.",
            "在 PingAI 服务端为当前工作区配置该代理，然后回到这里核对签名状态。",
          )}
        </li>
      </ol>
      <small>
        {tr(
          "Never enter a private key or recovery phrase in chat or on this page.",
          "请勿在对话或本页输入私钥或助记词。",
        )}
      </small>
    </div>
  );
}
