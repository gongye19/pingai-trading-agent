import { useEffect, useState, useSyncExternalStore } from "react";
import { ChevronDown, RefreshCw, ShieldCheck, Eye } from "lucide-react";
import { research } from "../../lib/api/research";
import { accountRequests, displayAmount, type AccountReader } from "../../lib/accounts/account-snapshot";
import type { Balance } from "../../lib/api/operations";
import { useText } from "../shared/language";
import { useOps, TradeReview } from "../operations/operations";
import { AccountLedger } from "./account-ledger";

export function AccountSkeleton() {
  const tr = useText();
  return (
    <div className="account-wait" role="status" aria-label={tr("Loading account", "正在加载账户")}>
      <div className="account-stats">
        <i />
        <div className="balances">
          <i />
          <i />
          <i />
        </div>
      </div>
      <div className="account-ledger">
        <i />
        <i />
        <i />
        <i />
      </div>
    </div>
  );
}

function useBalance(reader: AccountReader) {
  const { offline, refresh } = useOps();
  // Connectivity controls polling only. An in-flight read can still revoke the
  // binding after the operations poll goes offline.
  const snapshot = useSyncExternalStore(reader.subscribe, reader.current, reader.current);
  const [loading, load] = useState(true);
  const [counter, reload] = useState(0);
  useEffect(() => {
    if (offline) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const update = async () => {
      load(true);
      const next = await reader.refresh(() => research<Balance>("account"));
      if (disposed) return;
      load(false);
      if (next.unverified) void refresh();
      timer = setTimeout(update, 30000);
    };
    void update();
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, [reader, counter, offline, refresh]);
  return { ...snapshot, loading: loading && !offline, retry: () => reload((n) => n + 1) };
}

export function TestnetPanel({ reader }: { reader: AccountReader }) {
  const tr = useText(),
    { signing, trades, offline } = useOps();
  const { data, failed, loading, retry, unverified } = useBalance(reader);
  const [full, show] = useState(false);
  const [exact, precision] = useState(false);
  const { address } = reader;
  const stale = offline || failed;
  const reviews = accountRequests(trades, address, unverified);
  const requests = reviews.length > 0 && (
    <fieldset className="account-reviews" disabled={!!stale || loading}>
      <legend>{tr("Testnet requests", "测试网请求")}</legend>
      {reviews.map((x) => (
        <TradeReview key={x.id} item={x} />
      ))}
    </fieldset>
  );
  if (!data)
    return (
      <>
        {unverified || failed ? (
          <div className="account-error line" role="alert">
            {unverified
              ? tr(
                  "Account changed or session expired. Verify the connection.",
                  "账户已变更或会话已过期，请核对连接。",
                )
              : tr("Unable to load this account.", "账户加载失败。")}
            <button className="secondary" disabled={offline || loading} onClick={retry}>
              {tr("Retry", "重试")}
            </button>
          </div>
        ) : (
          !offline && <AccountSkeleton />
        )}
        {requests}
      </>
    );
  const stamp = new Date(data.asOf);
  return (
    <>
      <section data-account="testnet" className="account-stats" aria-busy={loading}>
        <div className="line">
          <div className="account-binding">
            <button
              className="address-toggle"
              aria-expanded={full}
              onClick={() => show(!full)}
              title={tr("Account address", "账户地址")}
            >
              <code>{full ? address : address.slice(0, 6) + "…" + address.slice(-4)}</code>
              <ChevronDown size={14} />
            </button>
            <small className="signing-state" data-signed={signing && !offline}>
              {signing && !offline ? <ShieldCheck size={14} /> : <Eye size={14} />}
              {offline
                ? tr("Signing unverified", "签名状态未核实")
                : signing
                  ? tr("Signing enabled", "签名已启用")
                  : tr("Read only", "只读")}
            </small>
          </div>
          <label className="account-precision">
            <input type="checkbox" checked={exact} onChange={(e) => precision(e.target.checked)} />
            {tr("Full precision", "完整精度")}
          </label>
        </div>
        <div className="balances">
          {[
            [tr("Equity", "权益"), data.equity],
            [tr("Available", "可用"), data.available],
            [tr("Margin", "保证金"), data.margin],
          ].map(([label, value]) => (
            <div key={label}>
              <small>{label} · USDC</small>
              <strong title={value}>{exact ? value : displayAmount(value)}</strong>
            </div>
          ))}
        </div>
        <footer className="line">
          <div role="status">
            <small>
              {tr("Updated ", "更新于 ")}
              <time dateTime={stamp.toISOString()}>
                {stamp.toLocaleString(tr("en-US", "zh-CN"), {
                  dateStyle: "medium",
                  timeStyle: "medium",
                })}
              </time>
            </small>
            {stale && (
              <span className="stale">
                {tr("Refresh failed · Stale data", "同步失败 · 数据已过期")}
              </span>
            )}
          </div>
          <button className="subtle" disabled={offline || loading} onClick={retry}>
            <RefreshCw size={14} />
            {loading ? tr("Refreshing…", "刷新中…") : tr("Refresh", "刷新")}
          </button>
        </footer>
      </section>
      <AccountLedger data={data} exact={exact} disabled={!!stale || loading} />
      {requests}
    </>
  );
}
