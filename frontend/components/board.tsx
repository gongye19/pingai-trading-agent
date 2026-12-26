import { useText } from "./language";
import { useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronRight,
  CirclePause,
  FlaskConical,
  GripVertical,
  Layers3,
  Play,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import { instrument, money, now, isStock } from "../lib/demo";
import { describe, type Commit, type Deployment, type Studio, type Paper } from "../lib/studio";
import { Coin } from "./art";
import { Sparkline } from "./performance";
import { Sheet } from "./panels";
import { Status } from "./overview";

export function StrategyBoard({
  data,
  go,
  commit,
}: {
  data: Studio;
  go: (path: string) => void;
  commit: Commit;
}) {
  const tr = useText();
  const [moving, drag] = useState("");
  const [over, hover] = useState(false);
  const [target, choose] = useState<Paper>();
  const [inspecting, inspect] = useState<Deployment>();
  const [filter, set] = useState("All");
  const exists = (s: Paper) => data.deployments.some((d) => d.paperId === s.id);
  const visible = (s: { active: boolean }) => filter === "All" || s.active === (filter === "Running");
  const list = data.strategies.filter(visible),
    deployed = data.deployments.filter(visible);
  const total = list.reduce((sum, s) => sum + (s.pnl ?? 0), 0);
  function review(s: Paper) {
    if (!isStock(s.symbol) && !exists(s) && s.active) choose(s);
  }
  return (
    <div className="studio stack">
      <div className="line board-filter">
        <div className="seg">
          {["All", "Running", "Paused"].map((f) => (
            <button key={f} onClick={() => set(f)} aria-pressed={filter === f}>
              {tr(f)}
            </button>
          ))}
        </div>
        <button className="subtle" onClick={() => go("experiments")}>
          <FlaskConical /> {tr("Experiment history")} <ArrowRight />
        </button>
      </div>
      <div className="board">
        <section className="lane">
          <div className="lane-title">
            <span className="task-icon">
              <Wallet size={18} />
            </span>
            <h2>{tr("Paper trading")}</h2>
            <span className="count">{list.length}</span>
            <b className={total >= 0 ? "pos" : "neg"}>{money(total, true)}</b>
          </div>
          <p>{tr("Simulated P&L · Local portfolio")}</p>
          {list.map((s) => {
            const allowed = !isStock(s.symbol) && !exists(s) && s.active;
            const source = data.trials.find((t) => t.id === s.trialId);
            return (
              <article
                className={"card ticket " + (moving === s.id ? "moving" : "")}
                key={s.id}
                draggable={allowed}
                onDragStart={(e) => {
                  if (!allowed) {
                    e.preventDefault();
                    return;
                  }
                  drag(s.id);
                  e.dataTransfer.effectAllowed = "copy";
                  e.dataTransfer.setData("text/plain", s.id);
                }}
                onDragEnd={() => {
                  drag("");
                  hover(false);
                }}
              >
                <div className="line">
                  <button className="entity" data-strategy={s.id} onClick={() => go("strategy/" + s.id)}>
                    <Coin asset={s.symbol} />
                    <span>
                      <b>{s.name}</b>
                      <small>
                        {instrument(s.symbol)} · v{s.version}
                      </small>
                    </span>
                  </button>
                  <div className="entity">
                    <Status active={s.active} />
                    {allowed && <GripVertical className="handle" size={16} />}
                  </div>
                </div>
                <div className="ticker">
                  <div>
                    <small>{tr("Net P&L")}</small>
                    <strong className={s.pnl === null ? "" : s.pnl >= 0 ? "pos" : "neg"}>
                      {s.pnl === null ? tr("No fills yet") : money(s.pnl, true)}
                    </strong>
                  </div>
                  {s.pnl !== null ? (
                    <Sparkline value={s.pnl} seed={s.seed} />
                  ) : (
                    <small>{tr("From Experiments")}</small>
                  )}
                </div>
                {source && <small>{tr(describe(source))}</small>}
                <div className="ticket-foot line">
                  <button className="subtle" onClick={() => go("strategy/" + s.id)}>
                    {tr("View strategy")} <ChevronRight />
                  </button>
                  {exists(s) ? (
                    <button
                      className="subtle"
                      onClick={() => inspect(data.deployments.find((d) => d.paperId === s.id))}
                    >
                      {tr("View testnet")} <ArrowUpRight />
                    </button>
                  ) : allowed ? (
                    <button className="subtle" onClick={() => review(s)}>
                      {tr("Review for testnet")} <ArrowUpRight />
                    </button>
                  ) : (
                    <small>{isStock(s.symbol) ? tr("Paper only") : tr("Paused")}</small>
                  )}
                </div>
              </article>
            );
          })}
          {!list.length && <p className="empty">{tr("No paper strategies in this view.")}</p>}
        </section>
        <section
          className={"lane execution-lane " + (over ? "is-over" : "")}
          onDragOver={(e) => {
            if (moving) {
              e.preventDefault();
              e.dataTransfer.dropEffect = "copy";
              hover(true);
            }
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node)) hover(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            const paper = data.strategies.find(
              (s) => s.id === moving && s.id === e.dataTransfer.getData("text/plain"),
            );
            if (paper) review(paper);
            hover(false);
            drag("");
          }}
        >
          <div className="lane-title">
            <span className="task-icon">
              <ShieldCheck size={18} />
            </span>
            <h2>{tr("Testnet")}</h2>
            <span className="count">{deployed.length}</span>
            <span className="tag">{tr("No real funds")}</span>
          </div>
          <p>{tr("Hyperliquid · Interface preview only")} </p>
          {deployed.map((d) => (
            <article className="card ticket" key={d.paperId}>
              <div className="line">
                <button className="entity" onClick={() => inspect(d)}>
                  <Coin asset={d.symbol} />
                  <span>
                    <b>{d.name}</b>
                    <small>
                      {tr("Testnet preview · v")}
                      {d.version}
                    </small>
                  </span>
                </button>
                <span className="status">{d.active ? tr("Preview") : tr("Paused")}</span>
              </div>
              <div className="ticker">
                <div>
                  <small>{tr("Net P&L")}</small>
                  <strong>{tr("No fills yet")}</strong>
                </div>
                <small>
                  {tr("Cap")} {money(d.cap)}
                </small>
              </div>
              <div className="line ticket-foot">
                <button className="subtle" onClick={() => inspect(d)}>
                  {tr("Review limits")} <ChevronRight />
                </button>
                <button
                  className="subtle"
                  onClick={() => {
                    commit(
                      {
                        deployments: data.deployments.map((x) =>
                          x.paperId === d.paperId ? { ...x, active: !x.active } : x,
                        ),
                      },
                      "pause",
                      d.active ? "Testnet preview paused" : "Testnet preview resumed",
                      d.name + " · Paper unchanged.",
                      d.paperId,
                    );
                  }}
                >
                  {d.active ? <CirclePause /> : <Play />}
                  {d.active ? tr("Pause preview") : tr("Resume preview")}
                </button>
              </div>
            </article>
          ))}
          <div className="drop-zone">
            <div className="ghost-art">
              <div />
              <div />
              <div>
                <Layers3 />
              </div>
            </div>
            <h2>{over ? tr("Release to review") : tr("Drag a paper strategy here")}</h2>
            <p>
              {tr(
                "Digital assets only. Drag a card or select Review for testnet. The original paper strategy keeps its history and status. US stocks remain in simulation.",
              )}
            </p>
          </div>
        </section>
      </div>
      {target && (
        <Approval
          paper={target}
          close={() => choose(undefined)}
          add={(d) => {
            if (!exists(target)) {
              commit(
                { deployments: [d, ...data.deployments] },
                "update",
                "Testnet preview created",
                d.name + " · Separate local copy. No order sent.",
                d.paperId,
              );
              choose(undefined);
            }
          }}
        />
      )}
      {inspecting && (
        <Sheet title={tr("Testnet preview")} close={() => inspect(undefined)}>
          <div className="sheet-body stack">
            <h2>{inspecting.name}</h2>
            <small>
              {tr(
                "No testnet fills. Open the paper strategy for its backtest chart.",
                "暂无测试网成交，可在原模拟策略中查看回测 K 线。",
              )}
            </small>
            <div className="summary">
              <div>
                <span>{tr("Version")}</span>v{inspecting.version}
              </div>
              <div>
                <span>{tr("Created")}</span>
                {inspecting.date}
              </div>
              <div>
                <span>{tr("Exposure cap")}</span>
                {money(inspecting.cap)}
              </div>
              <div>
                <span>{tr("Per order")}</span>
                {money(inspecting.limit)}
              </div>
              <div>
                <span>{tr("Loss limit")}</span>
                {money(inspecting.stop)}
              </div>
              <div>
                <span>{tr("Validity")}</span>
                {tr(inspecting.expiry)}
              </div>
            </div>
            <p className="hint">
              {tr("Local review only. No account or execution permissions are connected.")}
            </p>
            <button className="secondary" onClick={() => go("strategy/" + inspecting.paperId)}>
              {tr("View original paper strategy")}
            </button>
          </div>
        </Sheet>
      )}
    </div>
  );
}

function Approval({
  paper: s,
  close,
  add,
}: {
  paper: Paper;
  close: () => void;
  add: (d: Deployment) => void;
}) {
  const tr = useText();
  const [cap, setCap] = useState(s.capital ?? Math.max(1000, s.amount * 5)),
    [limit, setLimit] = useState(s.amount),
    [stop, setStop] = useState(100),
    [expiry, setExpiry] = useState("7 days");
  const [checked, check] = useState(false);
  return (
    <Sheet title={tr("Review testnet copy")} close={close}>
      <form
        className="sheet-body stack"
        onChange={(e) => {
          if ((e.target as Element).getAttribute("type") !== "checkbox") check(false);
        }}
        onSubmit={(e) => {
          e.preventDefault();
          if (checked)
            add({
              paperId: s.id,
              name: s.name,
              symbol: s.symbol,
              version: s.version,
              cap,
              limit,
              stop,
              expiry,
              date: now(),
              active: true,
            });
        }}
      >
        <div className="entity">
          <Coin asset={s.symbol} />
          <div>
            <h2>{s.name}</h2>
            <small>
              {instrument(s.symbol)} {tr("· Frozen v")}
              {s.version}
            </small>
          </div>
        </div>
        <div className="summary">
          <div>
            <span>{tr("Target")}</span>
            {tr("Hyperliquid Testnet")}
          </div>
          <div>
            <span>{tr("Account")}</span>
            {tr("Local preview · Disconnected")}
          </div>
          <div>
            <span>{tr("Opening position")}</span>
            {tr("None")}
          </div>
          <div>
            <span>{tr("Entries")}</span>
            {tr("Confirm individually")}
          </div>
        </div>
        <div className="two-fields">
          <label>
            {tr("Exposure cap ($)")}{" "}
            <input
              type="number"
              required
              min={limit}
              max={10000000}
              step=".01"
              value={cap || ""}
              onChange={(e) => setCap(+e.target.value)}
            />
          </label>
          <label>
            {tr("Per order ($)")}{" "}
            <input
              type="number"
              required
              min={s.amount}
              max={cap}
              step=".01"
              value={limit || ""}
              onChange={(e) => setLimit(+e.target.value)}
            />
          </label>
        </div>
        <div className="two-fields">
          <label>
            {tr("Loss limit ($)")}{" "}
            <input
              type="number"
              required
              min="0.01"
              max={cap}
              step=".01"
              value={stop || ""}
              onChange={(e) => setStop(+e.target.value)}
            />
          </label>
          <label>
            {tr("Validity")}{" "}
            <select value={expiry} onChange={(e) => setExpiry(e.target.value)}>
              <option value="1 day">{tr("1 day")}</option>
              <option value="7 days">{tr("7 days")}</option>
              <option value="30 days">{tr("30 days")}</option>
            </select>
          </label>
        </div>
        <p className="hint">
          {tr("Order cap must cover")} {money(s.amount)}
          {tr(
            ". No paper balances, positions or returns will transfer. No account is connected and no order will be sent.",
          )}
        </p>
        <label className="checkline">
          <input required type="checkbox" checked={checked} onChange={(e) => check(e.target.checked)} />
          {tr("I reviewed the limits and want a separate testnet preview.")}
        </label>
        <div className="actions">
          <button className="secondary" type="button" onClick={close}>
            {tr("Cancel")}
          </button>
          <button disabled={!checked} className="primary">
            <Check />
            {tr("Create preview")}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
