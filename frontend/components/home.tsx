import { publishedStrategy } from "../lib/strategy-board";
import { ArrowUpRight, MessagesSquare, Radio, Crosshair, Layers, FlaskConical } from "lucide-react";
import type { Studio } from "../lib/studio";
import { useOps } from "./operations";
import { useText, useTime } from "./language";
import "./overview.css";

export function HomeOverview({
  data,
  go,
  openServer,
  choose,
}: {
  data: Studio;
  go: (to: string) => void;
  openServer: (kind: string, id: string) => void;
  choose: (id?: string) => void;
}) {
  const tr = useText(),
    time = useTime(),
    ops = useOps();
  const counts: {
    path: string;
    label: string;
    caption: string;
    icon: typeof Radio;
    total: number;
  }[] = (
    [
      ["task", "signals", tr("Signals"), Radio],
      ["alert", "tracking", tr("Tracking"), Crosshair],
      ["strategy", "strategies", tr("Strategies"), Layers],
    ] as const
  ).map(([kind, path, label, icon]) => ({
    path,
    label,
    icon,
    total: ops.items.filter((i) => i.kind === kind && i.state === "active").length,
    caption: tr("Running", "运行中"),
  }));
  counts.push({
    path: "experiments",
    label: tr("Experiments"),
    icon: FlaskConical,
    total:
      data.trials.filter((t) => t.state === "Completed").length +
      ops.items.filter((i) => i.kind === "idea" && i.state === "completed").length,
    caption: tr("Completed", "已完成"),
  });
  const recent = [
    ...ops.events.map((e) => ({
      id: "remote-" + e.id,
      title: e.title,
      date: e.created,
      open: () =>
        ops.items.some(
          (i) =>
            i.id === e.ref && (i.kind === "strategy" ? publishedStrategy(i) : i.state !== "draft"),
        )
          ? openServer(e.kind, e.ref)
          : e.kind === "experiment" && data.trials.some((t) => t.id === e.ref)
            ? go("experiment/" + e.ref)
            : go("activity"),
    })),
    ...data.events.map((e) => ({
      id: e.id,
      title: e.title === "Backtest started" ? tr("Backtest started", "已开始回测") : tr(e.title),
      date: e.time,
      open: () => go("activity"),
    })),
  ]
    .sort((a, b) => Date.parse(b.date) - Date.parse(a.date))
    .slice(0, 7);
  return (
    <section className="work-overview">
      <div className="line">
        <h2>{tr("Workspace summary", "工作区摘要")}</h2>
        <button className="primary" onClick={() => choose()}>
          {tr("New chat", "新对话")} <ArrowUpRight size={15} />
        </button>
      </div>
      {(ops.offline || !ops.enabled) && (
        <div role="alert">
          {tr(
            "Workspace offline. Server data may be outdated.",
            "工作区离线，服务端数据可能已过期。",
          )}{" "}
          {ops.enabled && (
            <button className="subtle" onClick={() => void ops.refresh()}>
              {tr("Retry", "重试")}
            </button>
          )}
        </div>
      )}
      <div className="overview-counts">
        {counts.map(({ path, label, caption, total, icon: Icon }) => (
          <button className="card" key={path} onClick={() => go(path)}>
            <span>
              <Icon size={16} />
              {label}
            </span>
            <b>{ops.loading || !ops.enabled || ops.offline ? "—" : total}</b>
            <small>{caption}</small>
          </button>
        ))}
      </div>
      <div className="overview-columns">
        <section className="card">
          <div className="line">
            <h2>{tr("Recent activity", "最近活动")}</h2>
            <button className="subtle" onClick={() => go("activity")}>
              {tr("View all", "查看全部")}
            </button>
          </div>
          {recent.map((e) => (
            <button className="overview-row" key={e.id} onClick={e.open}>
              <span>{e.title}</span>
              <small>{time(e.date)}</small>
            </button>
          ))}
          {!recent.length && (
            <p className="empty">
              {ops.loading ? tr("Loading…", "加载中…") : tr("No activity yet.", "暂无活动。")}
            </p>
          )}
        </section>
        <section className="card">
          <div className="line">
            <h2>{tr("Recent chats", "最近对话")}</h2>
          </div>
          {data.sessions?.slice(0, 5).map((s) => (
            <button className="overview-row" key={s.id} onClick={() => choose(s.id)}>
              <MessagesSquare size={16} />
              <span>{s.title || s.turns[0]?.question}</span>
            </button>
          ))}
          {!data.sessions?.length && (
            <p className="empty">
              {tr(
                "Start a chat to research an idea or track a price.",
                "开始对话，验证想法或跟踪价格。",
              )}
            </p>
          )}
        </section>
      </div>
    </section>
  );
}
