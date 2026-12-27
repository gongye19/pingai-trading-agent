import { ChevronRight } from "lucide-react";
import { recentNet, usd } from "../../lib/api/market";
import { itemName, type WorkItem } from "../../lib/api/operations";
import { publishedStrategy } from "../../lib/strategies/strategy-board";
import { Coin } from "../shared/art";
import { useText } from "../shared/language";
import { useOps } from "../operations/operations";
import { Heading, Status } from "./overview";

// Published strategies. Simulation rows show their forward ledger (net and 30-day curve);
// Testnet rows show only the exchange-verified net, never the simulated curve.
export function HomeStrategies({
  open,
  viewAll,
}: {
  open: (item: WorkItem) => void;
  viewAll: () => void;
}) {
  const tr = useText(),
    ops = useOps();
  const now = Date.now();
  const rows = ops.items
    .filter((i) => publishedStrategy(i) && i.state !== "cancelled")
    .sort((a, b) => Number(b.state === "active") - Number(a.state === "active"))
    .slice(0, 5);
  return (
    <section className="card">
      <Heading title={tr("Strategies")} action={viewAll} />
      <div className="strategy-table">
        <div className="s-row col-label">
          <span>{tr("Strategy")}</span>
          <span>{tr("Status")}</span>
          <span>{tr("30D trend")}</span>
          <span>{tr("Net P&L")}</span>
          <span />
        </div>
        {rows.map((x) => {
          const testnet = x.spec.executionMode === "testnet";
          const value = testnet ? x.testnet?.net : x.result.net;
          const net = value == null ? null : Number(value);
          const trend = testnet ? [] : recentNet(x.result.points, now);
          return (
            <button className="s-row" key={x.id} data-server={x.id} onClick={() => open(x)}>
              <span className="entity">
                <Coin asset={x.spec.symbol ?? ""} size={35} />
                <span>
                  <b>{itemName(x)}</b>
                  <small>
                    {testnet ? "Testnet" : tr("Simulation", "模拟跟踪")} · {x.spec.symbol}
                  </small>
                </span>
              </span>
              <span>
                <Status active={x.state === "active"} />
              </span>
              <span>
                {trend.length > 1 ? (
                  <Trend points={trend} up={trend.at(-1)! >= trend[0]} />
                ) : (
                  <small>—</small>
                )}
              </span>
              <strong className={net == null ? "" : net >= 0 ? "pos" : "neg"}>
                {net == null || !Number.isFinite(net) ? "—" : usd(net, true)}
              </strong>
              <ChevronRight className="chev" />
            </button>
          );
        })}
        {!rows.length && (
          <p className="empty">
            {ops.loading
              ? tr("Loading…", "加载中…")
              : tr("No published strategies yet.", "还没有发布的策略。")}
          </p>
        )}
      </div>
    </section>
  );
}

function Trend({ points, up }: { points: number[]; up: boolean }) {
  const min = Math.min(...points),
    max = Math.max(...points);
  return (
    <svg viewBox="0 0 100 32" className="sparkline" aria-hidden="true">
      <polyline
        fill="none"
        stroke={up ? "var(--green)" : "var(--red)"}
        strokeWidth="1.65"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={points
          .map(
            (v, i) =>
              ((i * 98) / (points.length - 1) + 1).toFixed(2) +
              "," +
              (28 - ((v - min) / (max - min || 1)) * 24).toFixed(2),
          )
          .join(" ")}
      />
    </svg>
  );
}
