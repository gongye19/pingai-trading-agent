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
  LockKeyhole,
  Play,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import { instrument, money, now, type Market } from "../lib/demo";
import { describe, type Commit, type Deployment, type Studio, type Paper } from "../lib/studio";
import { Coin } from "./art";
import { Sparkline } from "./performance";
import { Sheet } from "./panels";
import { Status } from "./overview";

export function StrategyBoard({
  market,
  data,
  go,
  commit,
}: {
  market: Market;
  data: Studio;
  go: (path: string) => void;
  commit: Commit;
}) {
  const [moving, drag] = useState("");
  const [over, hover] = useState(false);
  const [target, choose] = useState<Paper>();
  const [inspecting, inspect] = useState<Deployment>();
  const [filter, set] = useState("All");
  const crypto = market === "crypto";
  const exists = (s: Paper) => data.deployments.some((d) => d.paperId === s.id);
  const visible = (s: { active: boolean }) => filter === "All" || s.active === (filter === "Running");
  const list = data.strategies.filter(visible),
    deployed = data.deployments.filter(visible);
  const total = list.reduce((sum, s) => sum + (s.pnl ?? 0), 0);
  function review(s: Paper) {
    if (crypto && !exists(s) && s.active) choose(s);
  }
  return (
    <div className="studio stack">
      <div className="line board-filter">
        <div className="seg">
          {["All", "Running", "Paused"].map((f) => (
            <button key={f} onClick={() => set(f)} aria-pressed={filter === f}>
              {f}
            </button>
          ))}
        </div>
        <button className="subtle" onClick={() => go("experiments")}>
          <FlaskConical /> Experiment history <ArrowRight />
        </button>
      </div>
      <div className="board">
        <section className="lane">
          <div className="lane-title">
            <span className="task-icon">
              <Wallet size={18} />
            </span>
            <h2>Paper trading</h2>
            <span className="count">{list.length}</span>
            <b className={total >= 0 ? "pos" : "neg"}>{money(total, true)}</b>
          </div>
          <p>Simulated P&L · Local portfolio</p>
          {list.map((s) => {
            const allowed = crypto && !exists(s) && s.active;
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
                  <button className="entity" onClick={() => go("strategy/" + s.id)}>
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
                    <small>Net P&L</small>
                    <strong className={s.pnl === null ? "" : s.pnl >= 0 ? "pos" : "neg"}>
                      {s.pnl === null ? "No fills yet" : money(s.pnl, true)}
                    </strong>
                  </div>
                  {s.pnl !== null ? (
                    <Sparkline value={s.pnl} seed={s.seed} />
                  ) : (
                    <small>From Experiments</small>
                  )}
                </div>
                {source && <small>{describe(source)}</small>}
                <div className="ticket-foot line">
                  <button className="subtle" onClick={() => go("strategy/" + s.id)}>
                    View strategy <ChevronRight />
                  </button>
                  {exists(s) ? (
                    <button
                      className="subtle"
                      onClick={() => inspect(data.deployments.find((d) => d.paperId === s.id))}
                    >
                      View testnet <ArrowUpRight />
                    </button>
                  ) : allowed ? (
                    <button className="subtle" onClick={() => review(s)}>
                      Review for testnet <ArrowUpRight />
                    </button>
                  ) : (
                    <small>{crypto ? "Paused" : "Paper only"}</small>
                  )}
                </div>
              </article>
            );
          })}
          {!list.length && <p className="empty">No paper strategies in this view.</p>}
        </section>
        <section
          className={"lane execution-lane " + (over ? "is-over" : "")}
          onDragOver={(e) => {
            if (crypto && moving) {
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
            <h2>Testnet</h2>
            <span className="count">{deployed.length}</span>
            <span className="tag">No real funds</span>
          </div>
          <p>
            {crypto ? "Hyperliquid · Interface preview only" : "US equities · Execution unavailable"}
          </p>
          {deployed.map((d) => (
            <article className="card ticket" key={d.paperId}>
              <div className="line">
                <button className="entity" onClick={() => inspect(d)}>
                  <Coin asset={d.symbol} />
                  <span>
                    <b>{d.name}</b>
                    <small>Testnet preview · v{d.version}</small>
                  </span>
                </button>
                <span className="status">{d.active ? "Preview" : "Paused"}</span>
              </div>
              <div className="ticker">
                <div>
                  <small>Net P&L</small>
                  <strong>No fills yet</strong>
                </div>
                <small>Cap {money(d.cap)}</small>
              </div>
              <div className="line ticket-foot">
                <button className="subtle" onClick={() => inspect(d)}>
                  Review limits <ChevronRight />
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
                    );
                  }}
                >
                  {d.active ? <CirclePause /> : <Play />}
                  {d.active ? "Pause preview" : "Resume preview"}
                </button>
              </div>
            </article>
          ))}
          <div className="drop-zone">
            <div className="ghost-art">
              <div />
              <div />
              <div>{crypto ? <Layers3 /> : <LockKeyhole />}</div>
            </div>
            <h2>
              {crypto
                ? over
                  ? "Release to review"
                  : "Drag a paper strategy here"
                : "Paper trading only"}
            </h2>
            <p>
              {crypto
                ? "Drag a card or select Review for testnet. The original paper strategy keeps its own history and status."
                : "US stocks are simulated. Switch to Digital Assets to preview the testnet approval flow."}
            </p>
            {!crypto && (
              <button
                className="secondary"
                onClick={() => {
                  location.hash = "crypto/strategies";
                }}
              >
                View digital assets <ArrowRight />
              </button>
            )}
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
              );
              choose(undefined);
            }
          }}
        />
      )}
      {inspecting && (
        <Sheet title="Testnet preview" close={() => inspect(undefined)}>
          <div className="sheet-body stack">
            <h2>{inspecting.name}</h2>
            <div className="summary">
              <div>
                <span>Version</span>v{inspecting.version}
              </div>
              <div>
                <span>Created</span>
                {inspecting.date}
              </div>
              <div>
                <span>Exposure cap</span>
                {money(inspecting.cap)}
              </div>
              <div>
                <span>Per order</span>
                {money(inspecting.limit)}
              </div>
              <div>
                <span>Loss limit</span>
                {money(inspecting.stop)}
              </div>
              <div>
                <span>Validity</span>
                {inspecting.expiry}
              </div>
            </div>
            <p className="hint">Local review only. No account or execution permissions are connected.</p>
            <button className="secondary" onClick={() => go("strategy/" + inspecting.paperId)}>
              View original paper strategy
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
  const [cap, setCap] = useState(s.capital ?? Math.max(1000, s.amount * 5)),
    [limit, setLimit] = useState(s.amount),
    [stop, setStop] = useState(100),
    [expiry, setExpiry] = useState("7 days");
  const [checked, check] = useState(false);
  return (
    <Sheet title="Review testnet copy" close={close}>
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
              {instrument(s.symbol)} · Frozen v{s.version}
            </small>
          </div>
        </div>
        <div className="summary">
          <div>
            <span>Target</span>Hyperliquid Testnet
          </div>
          <div>
            <span>Account</span>Local preview · Disconnected
          </div>
          <div>
            <span>Opening position</span>None
          </div>
          <div>
            <span>Entries</span>Confirm individually
          </div>
        </div>
        <div className="two-fields">
          <label>
            Exposure cap ($)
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
            Per order ($)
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
            Loss limit ($)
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
            Validity
            <select value={expiry} onChange={(e) => setExpiry(e.target.value)}>
              <option>1 day</option>
              <option>7 days</option>
              <option>30 days</option>
            </select>
          </label>
        </div>
        <p className="hint">
          Order cap must cover {money(s.amount)}. No paper balances, positions or returns will transfer.
          No account is connected and no order will be sent.
        </p>
        <label className="checkline">
          <input required type="checkbox" checked={checked} onChange={(e) => check(e.target.checked)} />I
          reviewed the limits and want a separate testnet preview.
        </label>
        <div className="actions">
          <button className="secondary" type="button" onClick={close}>
            Cancel
          </button>
          <button disabled={!checked} className="primary">
            <Check />
            Create preview
          </button>
        </div>
      </form>
    </Sheet>
  );
}
