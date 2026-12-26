import { useState } from "react";
import { CheckCheck } from "lucide-react";
import type { Data, Item } from "../lib/demo";
import { useText } from "./language";
import { Events } from "./overview";

export function Activity({
  data,
  select,
  markAll,
}: {
  data: Data;
  select: (item: Item) => void;
  markAll: () => void;
}) {
  const tr = useText();
  const [filter, set] = useState("all");
  const list = data.events.filter(
    (e) => filter === "all" || (filter === "unread" ? !e.seen : (e.actor ?? "system") === filter),
  );
  const unread = data.events.filter((e) => !e.seen).length;
  return (
    <section className="card inbox">
      <div className="line inbox-tools">
        <div className="seg" role="group" aria-label={tr("Filter activity", "筛选动态")}>
          {[
            ["all", tr("All", "全部")],
            ["unread", tr("Unread", "未读")],
            ["ai", "AI"],
            ["user", tr("You", "我的")],
            ["system", tr("System", "系统")],
          ].map(([key, name]) => (
            <button key={key} aria-pressed={filter === key} onClick={() => set(key)}>
              {name}
            </button>
          ))}
        </div>
        <button className="subtle" disabled={!unread} onClick={markAll}>
          <CheckCheck size={16} />
          {tr("Mark all as read", "全部标为已读")}
        </button>
      </div>
      {filter === "unread" && !unread ? (
        <p className="empty">{tr("You’re all caught up.", "已读完全部消息。")}</p>
      ) : (
        <Events data={data} events={list} select={select} />
      )}
    </section>
  );
}
