import { NotebookBadge } from "../knowledge/notebook-badge";
import { monitorPage } from "../../lib/signals/monitors";
import { publishedStrategy } from "../../lib/strategies/strategy-board";
import { useText, useTime } from "../shared/language";
import { useOps } from "../operations/operations";
import { itemName } from "../../lib/api/operations";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronRight, Search, X } from "lucide-react";
import { label, type Item } from "../../lib/local/demo";
import { trialTitle, type Studio } from "../../lib/local/studio";

export function Sheet({
  children,
  title,
  close,
  center = false,
}: {
  children: ReactNode;
  title: string;
  close: () => void;
  center?: boolean;
}) {
  const tr = useText();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    const prior = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      el.close();
      document.body.style.overflow = prior;
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={center ? "center" : ""}
      aria-label={tr(title)}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="sheet-inner">
        <div className="sheet-head line">
          <h2>{tr(title)}</h2>
          <button className="icon-btn" aria-label={tr("Close")} onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function Finder({
  data,
  close,
  go,
}: {
  data: Studio;
  close: () => void;
  go: (s: string) => void;
}) {
  const tr = useText(),
    { items } = useOps();
  const [q, set] = useState("");
  // Server records first: they are the account's real tasks, alerts and tracked strategies.
  const results = [
    ...items
      .filter((x) => (x.kind === "strategy" ? publishedStrategy(x) : x.state !== "draft"))
      .map((x) => [
        itemName(x) + tr(" · Server", " · 服务端"),
        x.kind === "strategy"
          ? "Strategy"
          : x.kind === "idea"
            ? "Ideas"
            : monitorPage(x) === "tracking"
              ? "Tracking"
              : "Signals",
        "server/" + x.kind + "/" + x.id,
      ]),

    ...data.jobs.map((j) => [j.title, "Signals", "job/" + j.id]),
    ...data.trials.map((t) => [trialTitle(t), "Experiment", "experiment/" + t.id]),
    ...data.signals.map((s) => [label(s), "Signals", "job/" + s.id]),
    ...data.notes.map((n) => [
      [n.title, n.text, n.url].filter(Boolean).join(" · "),
      "Note",
      "notebook/" + n.id,
    ]),
    ...data.events.map((e) => [e.title, "Activity", "activity"]),
  ].filter(([text, type]) =>
    (text + " " + type + " " + tr(type) + " " + tr(text))
      .toLowerCase()
      .includes(q.toLowerCase().trim()),
  );
  return (
    <Sheet title={tr("Search workspace")} close={close} center>
      <div className="sheet-body stack">
        <div className="search-field">
          <Search />
          <input
            autoFocus
            aria-label={tr("Search workspace")}
            placeholder={tr("Search strategies, signals, notes…")}
            value={q}
            onChange={(e) => set(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing && results.length) {
                e.preventDefault();
                go(results[0][2]);
              }
            }}
          />
        </div>
        <div className="search-results">
          {results.map(([text, type, url], i) => (
            <button key={i} onClick={() => go(url)}>
              <span>{type === "Activity" || type === "Signals" ? tr(text) : text}</span>
              <small>
                {tr(type)}
                {type === "Note" && <NotebookBadge />}
              </small>
              <ChevronRight />
            </button>
          ))}
          {!results.length && <p>{tr("No matches. Try a different name or asset.")}</p>}
        </div>
      </div>
    </Sheet>
  );
}

export function EventDetail({ event, close }: { event: Item; close: () => void }) {
  const tr = useText(),
    time = useTime();
  return (
    <Sheet title={event.title} close={close}>
      <div className="sheet-body stack">
        <div className="line">
          <span className="tag">{tr("Local record", "本地记录")}</span>
          <small>{time(event.time)}</small>
        </div>
        <p className="explain">{tr(event.detail)}</p>
      </div>
    </Sheet>
  );
}
