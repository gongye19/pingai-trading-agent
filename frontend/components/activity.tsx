import { useState } from "react";

import type { Data, Item } from "../lib/demo";
import { useText } from "./language";
import { Events } from "./overview";

export function Activity({ data, select }: { data: Data; select: (item: Item) => void }) {
  const tr = useText();
  const [filter, set] = useState("all");
  const list = data.events.filter((e) => filter === "all" || (e.actor ?? "system") === filter);

  return (
    <section className="card inbox">
      <div className="line inbox-tools">
        <div className="seg" role="group" aria-label={tr("Filter activity", "筛选动态")}>
          {[
            ["all", tr("All", "全部")],

            ["ai", "AI"],
            ["user", tr("You", "我的")],
            ["system", tr("System", "系统")],
          ].map(([key, name]) => (
            <button key={key} aria-pressed={filter === key} onClick={() => set(key)}>
              {name}
            </button>
          ))}
        </div>
      </div>
      <Events data={data} events={list} select={select} />
    </section>
  );
}
