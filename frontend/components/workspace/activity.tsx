import { monitorTarget } from "../../lib/signals/monitors";
import { useState } from "react";
import { ArrowUpRight, Bot, CircleUserRound, Radio, Wallet, Layers, Clock3 } from "lucide-react";
import type { Data, Item } from "../../lib/local/demo";
import { useText, useTime } from "../shared/language";
import { userSignal } from "../../lib/signals/signal-inbox";
import { useOps } from "../operations/operations";

type Props = {
  data: Data;
  select: (item: Item) => void;
  open: (kind: string, ref: string) => void;
};
export function Activity({ data, select, open }: Props) {
  const tr = useText(),
    time = useTime(),
    ops = useOps();
  const [filter, set] = useState("all");
  const titles: Record<string, string> = {
    signals: tr("Signals"),
    tracking: tr("Tracking"),
    task: tr("Research report", "研究报告"),
    alert: tr("Price condition", "价格条件"),
    trade: "Testnet",
    account: "Hyperliquid",
    strategy: tr("Strategies"),
    idea: tr("Ideas", "想法"),
  };
  const local = data.events
    .filter((e) => !e.sample && (!e.id.startsWith("feed:") || userSignal(e.signalRef)))
    .map((e) => ({
      id: e.id,
      actor: e.actor ?? "system",
      title: e.title === "Backtest started" ? tr("Backtest started", "已开始回测") : tr(e.title),
      detail: e.signalRef ? tr("Signals") : e.area ? tr(e.area) : tr(e.kind),
      date: e.time,
      icon: e.actor === "ai" ? Bot : e.actor === "user" ? CircleUserRound : Layers,
      click: () => select(e),
    }));
  const records = ops.events.map((e) => ({
    id: "event-" + e.id,
    actor: "system",
    title: e.title === "Backtest started" ? tr("Backtest started", "已开始回测") : tr(e.title),
    detail: titles[monitorTarget(ops.items, e.kind, e.ref) ?? e.kind] ?? e.kind,
    date: e.created,
    icon: ["trade", "account"].includes(e.kind) ? Wallet : Radio,
    click: () => open(e.kind, e.ref),
  }));
  const list = [...local, ...records]
    .filter((e) => filter === "all" || filter === e.actor)
    .sort((a, b) => Date.parse(b.date) - Date.parse(a.date));
  return (
    <section className="activity-log">
      <div className="view-tabs" role="group" aria-label={tr("Filter activity", "筛选动态")}>
        {[
          ["all", tr("All", "全部")],
          ["ai", "AI"],
          ["user", tr("You", "我的")],
          ["system", tr("System", "系统")],
        ].map(([key, label]) => (
          <button key={key} aria-pressed={filter === key} onClick={() => set(key)}>
            {label}
          </button>
        ))}
      </div>
      {ops.offline && <p role="alert">{tr("Server sync interrupted", "服务端同步中断")}</p>}
      <div className="timeline" key={filter}>
        {list.map(({ id, actor, title, detail, date, icon: Icon, click }) => (
          <button className="activity-row" id={id} key={id} onClick={click}>
            <span data-actor={actor}>
              <Icon size={17} />
            </span>
            <span>
              <b>{title}</b>
              <small>{detail}</small>
            </span>
            <time title={time(date)}>{time(date, true)}</time>
            <ArrowUpRight size={15} />
          </button>
        ))}
        {!list.length && (
          <div className="empty-surface">
            <Clock3 />
            {ops.loading ? tr("Loading…", "正在加载…") : tr("No activity yet", "暂无动态")}
          </div>
        )}
      </div>
    </section>
  );
}
