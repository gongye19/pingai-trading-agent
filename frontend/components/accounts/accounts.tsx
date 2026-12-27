import { AdvancedOrders } from "./advanced-orders";
import { AccessGuide, SigningGuide } from "./wallet-access";
import { AgentAccess, ReadOnlyConnection } from "./agent-access";
import { Cable, Wallet } from "lucide-react";
import { useOps } from "../operations/operations";
import { useText } from "../shared/language";
import { AccountControls } from "./account-controls";
import { AccountSkeleton, TestnetPanel } from "./testnet";

function ConnectionStatus() {
  const tr = useText(),
    { enabled, offline, loading, refresh } = useOps();
  return (
    <div className="line" role="status">
      {!enabled
        ? tr("Workspace service unavailable", "工作区服务不可用")
        : loading
          ? tr("Checking connection…", "正在检查连接…")
          : tr("Unable to verify the connected account.", "无法核实账户连接。")}
      {enabled && !loading && offline && (
        <button className="secondary" onClick={() => void refresh()}>
          {tr("Retry", "重试")}
        </button>
      )}
    </div>
  );
}
export function Connections() {
  const tr = useText(),
    { address, offline, enabled, loading } = useOps();
  return (
    <section className="setting-card">
      <div className="setting-body exchange">
        <h2>
          <Cable size={18} />
          Hyperliquid <small>Testnet</small>
        </h2>
        {!enabled || offline || loading ? (
          <ConnectionStatus />
        ) : address ? (
          <AgentAccess key={address} owner={address} />
        ) : (
          <ReadOnlyConnection />
        )}
        <SigningGuide />
      </div>
    </section>
  );
}
export function TradingAccounts({ settings }: { settings: () => void }) {
  const tr = useText(),
    { account, offline, enabled, loading } = useOps();
  return (
    <div className="exchange">
      <div className="line">
        <h2>
          <Wallet size={20} />
          Hyperliquid <small>Testnet</small>
        </h2>
        <button className="secondary" onClick={settings}>
          <Cable size={15} />
          {tr("Connections", "连接管理")}
        </button>
      </div>
      {(!enabled || offline) && <ConnectionStatus />}
      {loading && <AccountSkeleton />}
      {account && enabled && !offline && !loading && (
        <AccountControls reader={account} key={`controls-${account.key}`} />
      )}
      {account ? (
        <>
          <TestnetPanel key={account.key} reader={account} />
          <AdvancedOrders key={"advanced-" + account.key} reader={account} />
        </>
      ) : (
        enabled && !loading && !offline && <AccessGuide settings={settings} />
      )}
    </div>
  );
}
