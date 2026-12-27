import { AccessGuide, SigningGuide } from "./wallet-access";
import { useState } from "react";
import { Cable, Wallet } from "lucide-react";
import { research } from "../../lib/api/research";
import { useAction, useOps } from "../operations/operations";
import { useText } from "../shared/language";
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
    { address, signing, offline, enabled, loading, forgetAccount } = useOps();
  const { act, busy, error } = useAction();
  const [confirm, setConfirm] = useState(false);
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
          <>
            <b>{signing ? tr("Signing enabled", "签名已启用") : tr("Read only", "只读")}</b>
            <code>{address}</code>
            {confirm ? (
              <div className="stack">
                <p>
                  {tr(
                    "Disconnect this wallet? Open orders will remain on Hyperliquid.",
                    "断开这个钱包？交易所内已有挂单仍会保留。",
                  )}
                </p>
                <div className="actions start">
                  <button className="secondary" disabled={busy} onClick={() => setConfirm(false)}>
                    {tr("Cancel")}
                  </button>
                  <button
                    className="primary"
                    disabled={busy}
                    onClick={() =>
                      void act(async () => {
                        await research("wallet", "POST", { address: null });
                        forgetAccount();
                        setConfirm(false);
                      })
                    }
                  >
                    {tr("Confirm disconnect", "确认断开")}
                  </button>
                </div>
              </div>
            ) : (
              <div>
                <button className="secondary" onClick={() => setConfirm(true)}>
                  {tr("Disconnect", "断开连接")}
                </button>
              </div>
            )}
          </>
        ) : (
          <form
            className="op-fields"
            onSubmit={(e) => {
              e.preventDefault();
              const address = new FormData(e.currentTarget).get("address");
              void act(() => research("wallet", "POST", { address }));
            }}
          >
            <label>
              {tr("Account address · Not the API Wallet", "账户公开地址 · 请勿填 API Wallet 地址")}
              <input
                name="address"
                autoComplete="off"
                required
                pattern="0x[0-9a-fA-F]{40}"
                placeholder="0x…"
              />
            </label>
            <button className="primary" disabled={busy}>
              {tr("Connect read-only", "只读连接")}
            </button>
          </form>
        )}
        {enabled && !loading && !offline && !signing && <SigningGuide />}
        {error && <small role="alert">{error}</small>}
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
      {account ? (
        <TestnetPanel key={account.key} reader={account} />
      ) : (
        enabled && !loading && !offline && <AccessGuide settings={settings} />
      )}
    </div>
  );
}
