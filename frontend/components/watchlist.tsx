import { useMemo, useState } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  Plus,
  SlidersHorizontal,
} from "lucide-react";
import { assets, info, days, money, quoteHistory, type Asset, type Period } from "../lib/demo";
import { Coin } from "./art";
import { useText } from "./language";
import { Plot, PeriodPicker } from "./performance";

export function Watchlist({
  watch,
  choice,
  select,
  onRange,
  asOf,
  show,
  edit,
}: {
  watch: Asset[];
  choice?: Asset;
  select: (s: Asset) => void;
  onRange: (s: Asset, r: Period) => void;
  asOf: number;
  show: (asset: Asset) => void;
  edit: () => void;
}) {
  const tr = useText();
  const [period, choose] = useState<Period>("1D");
  const symbol = choice && watch.includes(choice) ? choice : watch[0];
  const points = useMemo(() => (symbol ? quoteHistory(symbol, period) : []), [symbol, period]);
  if (!symbol)
    return (
      <section className="card quotes">
        <h2>{tr("Watchlist")}</h2>
        <div className="empty stack">
          <p>{tr("Follow assets to see their prices here.", "添加想关注的标的，在这里查看行情。")}</p>
          <button className="secondary" data-edit-watch onClick={edit}>
            <Plus />
            {tr("Add an asset")}
          </button>
        </div>
      </section>
    );
  const quote = info(symbol),
    change = quote.price - points[0];
  const Icon = change < 0 ? ArrowDownRight : ArrowUpRight;
  return (
    <section className="card performance quotes">
      <div className="line quote-head">
        <div className="quote-choice">
          <h2>{tr("Watchlist")}</h2>
          <span className="divider" />
          <label className="symbol-picker">
            <Coin asset={symbol} size={24} />
            <b>{symbol}</b>
            <ChevronDown size={15} />
            <select
              aria-label={tr("Select asset", "选择标的")}
              value={symbol}
              onChange={(e) => select(e.target.value as Asset)}
            >
              {watch.map((a) => (
                <option value={a} key={a}>
                  {a} · {info(a).name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button
          className="icon-btn"
          aria-label={tr("Edit watchlist")}
          title={tr("Edit watchlist")}
          data-edit-watch
          onClick={edit}
        >
          <SlidersHorizontal />
        </button>
      </div>
      <div className="chart-top">
        <div>
          <button
            className="figure"
            onClick={() => show(symbol)}
            aria-label={tr("View " + symbol + " details", "查看 " + symbol + " 详情")}
          >
            {money(quote.price)} <ChevronRight size={18} />
          </button>
          <div className="change">
            <span className={change < 0 ? "neg" : "pos"}>
              <Icon size={16} />
              {money(change, true)} ({(change > 0 ? "+" : "") + ((change / points[0]) * 100).toFixed(2)}
              %)
            </span>
            {period === "1D"
              ? tr("past 24 hours")
              : tr("past " + days[period] + " days", "过去 " + days[period] + " 天")}
          </div>
        </div>
        <PeriodPicker
          range={period}
          choose={(r) => {
            choose(r);
            onRange(symbol, r);
          }}
        />
      </div>
      <Plot
        key={symbol + period}
        chartLabel={tr(symbol + " price history", symbol + " 历史价格")}
        points={points}
        period={period}
        asOf={asOf}
      />
      <div className="totals">
        <div>
          {tr("Open", "区间开盘")}
          <strong>{money(points[0])}</strong>
        </div>
        <div>
          {tr("High", "区间最高")}
          <strong>{money(Math.max(...points))}</strong>
        </div>
        <div>
          {tr("Low", "区间最低")}
          <strong>{money(Math.min(...points))}</strong>
        </div>
      </div>
    </section>
  );
}
