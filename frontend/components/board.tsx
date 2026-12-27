import { ForwardForm, WorkCard, useOps } from "./operations";
import { serverItems } from "../lib/operations";
import { useState } from "react";
import {
  Archive,
  ArrowLeft,
  ArrowRight,
  Check,
  Ellipsis,
  FlaskConical,
  GripVertical,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import { instrument, money, now, isStock, id } from "../lib/demo";
import {
  describe,
  newTrial,
  simulate,
  canPublish,
  trialTitle,
  periodName,
  type Commit,
  type Deployment,
  type Studio,
  type Paper,
} from "../lib/studio";
import {
  boardCards,
  cardId,
  laneOf,
  lanes,
  setArchived,
  transition,
  type Card,
  type Lane,
} from "../lib/board";
import { Coin } from "./art";
import { Sparkline } from "./performance";
import { Sheet } from "./panels";
import { useText } from "./language";

const icons = { experiment: FlaskConical, paper: Wallet, live: ShieldCheck, archived: Archive };
const title = (c: Card) => (c.kind === "experiment" ? trialTitle(c.value) : c.value.name);
const path = (c: Card) =>
  c.kind === "experiment"
    ? "experiment/" + c.value.id + "/board"
    : c.kind === "paper"
      ? "strategy/" + c.value.id
      : "deployment/" + (c.value.previewId ?? c.value.paperId);
type BoardProps = {
  query: string;
  publish: (t: import("../lib/studio").Trial) => void;
  data: Studio;
  go: (path: string) => void;
  commit: Commit;
};

function Ticket({ card, open, options }: { card: Card; open: () => void; options: () => void }) {
  const tr = useText();
  const symbol = card.kind === "experiment" ? card.value.rule?.symbol : card.value.symbol;
  const run =
    card.kind === "experiment" && card.value.rule && card.value.state === "Completed"
      ? (card.value.result ?? (card.value.remote ? null : simulate(card.value)))
      : null;
  const pnl = card.kind === "paper" ? card.value.pnl : run?.net;
  const status =
    card.kind === "experiment"
      ? tr(card.value.state)
      : card.kind === "live"
        ? tr("Draft", "草稿")
        : card.value.active
          ? tr("Running")
          : tr("Paused");
  const summary =
    card.kind === "experiment"
      ? card.value.rule
        ? tr(describe(card.value))
        : tr("Research idea")
      : card.kind === "paper"
        ? tr("Net P&L")
        : tr("Exposure cap");
  return (
    <>
      <button
        className="ticket-link"
        data-strategy={card.kind === "paper" ? card.value.id : undefined}
        aria-label={title(card)}
        onClick={open}
      >
        <span className="ticket-asset">
          {symbol ? <Coin asset={symbol} size={26} /> : <FlaskConical size={20} />}
          {symbol ?? tr("Research", "研究")} <span>·</span>{" "}
          {card.kind === "experiment"
            ? tr(periodName(card.value.window))
            : "v" + card.value.version}
        </span>
        <b className="ticket-name">{tr(title(card))}</b>
        <small className="ticket-summary">{summary}</small>
        <span className="ticket-value">
          {card.kind === "live" ? (
            <strong>{money(card.value.cap)}</strong>
          ) : pnl != null ? (
            <strong className={pnl < 0 ? "neg" : "pos"}>{money(pnl, true)}</strong>
          ) : (
            <small>
              {card.kind === "paper" ? tr("No fills yet") : tr("Awaiting results", "等待结果")}
            </small>
          )}
          {card.kind === "paper" && pnl != null && <Sparkline value={pnl} seed={card.value.seed} />}
        </span>
        <span className="ticket-meta">
          <span>
            {card.value.archived
              ? card.kind === "experiment"
                ? tr("Experiment")
                : card.kind === "paper"
                  ? tr("Paper trading", "模拟盘")
                  : card.value.target === "mainnet"
                    ? "Mainnet"
                    : tr("Legacy Testnet preview", "旧版 Testnet 预览")
              : status}
          </span>
          {card.kind === "paper" && isStock(card.value.symbol) ? (
            <small>{tr("Local replay", "本地回放")}</small>
          ) : (
            <GripVertical size={14} />
          )}
        </span>
      </button>
      <button
        className="icon-btn ticket-menu"
        onClick={options}
        aria-label={tr("Move ", "移动 ") + title(card)}
      >
        <Ellipsis size={16} />
      </button>
    </>
  );
}

export function StrategyBoard({ query, data, go, commit, publish }: BoardProps) {
  const tr = useText();
  const [dragging, drag] = useState("");
  const [over, hover] = useState<Lane>();
  const [menu, options] = useState<Card>();
  const [target, choose] = useState<Paper>();
  const [pending, review] = useState<{
    card: Card;
    action: "archive" | "restore" | "revise" | "returnPaper";
  }>();
  const [message, say] = useState("");
  const [filter, set] = useState("All");
  const [forward, configure] = useState<import("../lib/studio").Trial>();
  const ops = useOps();
  const tracking = serverItems(ops.items, "strategy", query).filter(
    (x) => filter === "All" || (filter === "Running") === (x.state === "active"),
  );
  const names = {
    experiment: tr("Experiments"),
    paper: tr("Paper trading", "模拟盘"),
    live: tr("Live", "实盘"),
    archived: tr("Archived", "废弃"),
  };
  const empty = {
    experiment: tr("New experiments appear here.", "新实验会出现在这里。"),
    paper: tr("Publish a backtest from Experiments.", "从实验页发布完成的回测。"),
    live: tr(
      "Drag a running crypto paper strategy here to draft live limits.",
      "拖入运行中的虚拟资产模拟策略，复核后保存实盘草稿。",
    ),
    archived: tr("Drag here to archive. History is kept.", "拖到这里废弃，保留历史记录。"),
  };
  const cards = boardCards(data)
    .filter((c): boolean => c.kind !== "experiment")
    .filter((c) => {
      const symbol = c.kind === "experiment" ? c.value.rule?.symbol : c.value.symbol;
      const idea = c.kind === "experiment" ? c.value.idea : "";
      return [title(c), tr(title(c)), symbol, idea, tr(idea), names[laneOf(c)]]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase());
    })
    .filter(
      (c) =>
        filter === "All" ||
        (c.kind === "paper" && !c.value.archived && c.value.active === (filter === "Running")),
    );
  const blocked = {
    research: tr(
      "Historical experiments are research only. Testnet execution is unavailable.",
      "历史回测仅供研究，尚不能发布到测试网。",
    ),
    paperFirst: tr(
      "Start in paper trading on Testnet before reviewing Mainnet limits.",
      "请先进入模拟盘（Testnet），再复核实盘（Mainnet）配置。",
    ),
    finish: tr(
      "Complete a price backtest with at least one fill first.",
      "请先完成有成交的价格回测。",
    ),
    paused: tr("Resume this paper strategy before reviewing Mainnet limits.", "请先恢复模拟策略。"),
    unsupported: tr("US stocks support local replay only.", "美股目前仅支持本地回放。"),
    liveExists: tr(
      "Archive the existing Mainnet draft first. The paper strategy stays separate.",
      "已有实盘草稿，请先废弃该草稿。模拟盘独立保留。",
    ),
    restoreFirst: tr("Restore this card to its original stage first.", "请先将卡片恢复到原阶段。"),
    reviewAgain: tr(
      "Use the original paper card to request a new Mainnet draft.",
      "请从原模拟卡片重新创建实盘草稿。",
    ),
  };
  function move(card: Card, to: Lane) {
    options(undefined);
    say("");
    if (card.kind === "experiment" && card.value.state === "Running") {
      say(tr("Cancel the running experiment first.", "请先取消正在运行的实验。"));
      return;
    }
    const action = transition(data, card, to, card.kind === "paper" && isStock(card.value.symbol));
    if (action === "research" && ops.enabled && card.kind === "experiment") {
      if (!card.value.result?.fills.length) say(blocked.finish);
      else configure(card.value);
      return;
    }
    if (action === "none") return;
    if (action === "openPaper" && card.kind === "live") {
      go("strategy/" + card.value.paperId);
      return;
    }
    if (action === "publish" && card.kind === "experiment") {
      if (!canPublish(card.value, data.strategies)) {
        say(blocked.finish);
        return;
      }
      publish(card.value);
      return;
    }
    if (action === "review" && card.kind === "paper") {
      choose(card.value);
      return;
    }
    if (
      action === "archive" ||
      action === "restore" ||
      action === "revise" ||
      action === "returnPaper"
    ) {
      review({ card, action });
      return;
    }
    if (action in blocked) say(blocked[action as keyof typeof blocked]);
  }
  const descriptions = {
    archive: tr(
      "Archive this card and preserve its history?",
      "废弃该卡片并停止它的运行？历史记录会保留。",
    ),
    restore: tr(
      "Restore this card to its previous stage? Paper strategies return paused.",
      "恢复到原阶段？恢复后的模拟策略保持暂停。",
    ),
    revise: tr(
      "Archive this paper version and create a new experiment draft with its rules?",
      "废弃此模拟版本，并沿用它的规则新建实验草稿？",
    ),
    returnPaper: tr(
      "Archive the Mainnet draft? The original paper strategy and its history will remain.",
      "废弃实盘草稿并返回模拟盘？原模拟策略及其历史会保留。",
    ),
  };
  function apply() {
    if (!pending) return;
    const { card, action } = pending;
    const values = setArchived(data, card, action !== "restore");
    if (action === "revise" && card.kind === "paper") {
      const s = card.value,
        source = data.trials.find((t) => t.id === s.trialId);
      const draft = source ?? {
        ...newTrial(
          "Buy " + s.symbol + " when it " + s.direction + " " + s.pct + "% from the session open.",
          isStock(s.symbol),
        ),
        rule: {
          symbol: s.symbol,
          direction: s.direction,
          pct: s.pct,
          amount: s.amount,
          name: s.name,
        },
        basis: "Session open" as const,
        window: 30,
        hold: 0,
      };
      values.trials = [
        {
          ...draft,
          archived: false,
          state: "Draft",
          id: id(),
          parent: source?.id,
          noteId: source?.noteId,
          date: now(),
          result: undefined,
          recent: undefined,
        },
        ...data.trials,
      ];
    }
    const messages = {
      archive: tr("Archived", "已废弃"),
      restore: tr("Restored", "已恢复"),
      revise: tr("Experiment draft created", "已创建实验草稿"),
      returnPaper: tr("Returned to paper", "已返回模拟盘"),
    };
    commit(
      values,
      "update",
      messages[action],
      names[card.kind] + " · " + title(card),
      card.kind === "paper" ? card.value.id : card.kind === "live" ? card.value.paperId : undefined,
    );
    review(undefined);
    set("All");
  }
  return (
    <div className="board-view">
      <div className="line board-tools">
        <div className="seg">
          {["All", "Running", "Paused"].map((f) => (
            <button key={f} aria-pressed={filter === f} onClick={() => set(f)}>
              {tr(f)}
            </button>
          ))}
        </div>
        <small>
          <ShieldCheck size={15} />
          {!ops.enabled
            ? tr("Hyperliquid disconnected · Local records only", "Hyperliquid 未连接 · 仅本地记录")
            : tr(
                "Simulation sends no orders. Testnet automation requires signing.",
                "模拟跟踪不下单。Testnet 自动下单需要签名。",
              )}
        </small>
      </div>
      {message && (
        <div role="status" className="hint board-feedback">
          {message}
          <button onClick={() => say("")}>{tr("Dismiss", "知道了")}</button>
        </div>
      )}
      <div className="board">
        {lanes
          .filter((lane) => lane !== "experiment")
          .map((lane) => {
            const list = cards.filter((c) => laneOf(c) === lane);
            const Icon = icons[lane];
            return (
              <section
                key={lane}
                data-lane={lane}
                className={"lane " + (over === lane ? "is-over" : "")}
                onDragOver={(e) => {
                  if (!dragging) return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect = lane === "live" ? "copy" : "move";
                  hover(lane);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node)) hover(undefined);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  const card = cards.find(
                    (c) =>
                      cardId(c) === dragging && cardId(c) === e.dataTransfer.getData("text/plain"),
                  );
                  if (card) move(card, lane);
                  drag("");
                  hover(undefined);
                }}
              >
                <div className="lane-title">
                  <Icon size={16} />
                  <h2>{names[lane]}</h2>
                  <span className="count">
                    {list.length + (lane === "paper" ? tracking.length : 0)}
                  </span>
                  {(lane === "paper" || lane === "live") && (
                    <small>
                      {lane === "paper" ? tr("Simulation / Testnet", "模拟 / Testnet") : "Mainnet"}
                    </small>
                  )}
                </div>
                {lane === "paper" && tracking.map((x) => <WorkCard item={x} go={go} key={x.id} />)}
                {list.map((card) => (
                  <article
                    key={cardId(card)}
                    data-card={cardId(card)}
                    className={"card ticket " + (dragging === cardId(card) ? "moving" : "")}
                    draggable
                    onDragStart={(e) => {
                      say("");
                      drag(cardId(card));
                      e.dataTransfer.setData("text/plain", cardId(card));
                      e.dataTransfer.effectAllowed = "copyMove";
                    }}
                    onDragEnd={() => {
                      drag("");
                      hover(undefined);
                    }}
                  >
                    <Ticket card={card} open={() => go(path(card))} options={() => options(card)} />
                  </article>
                ))}
                {!list.length && !(lane === "paper" && tracking.length) && (
                  <p className="blank-lane">
                    {filter === "All" && !query.trim()
                      ? empty[lane]
                      : tr("No matches", "没有符合条件的卡片")}
                  </p>
                )}
              </section>
            );
          })}
      </div>
      {forward && (
        <Sheet center title={tr("Forward tracking", "前向跟踪")} close={() => configure(undefined)}>
          <div className="sheet-body">
            <ForwardForm trial={forward} done={() => configure(undefined)} />
          </div>
        </Sheet>
      )}
      {menu && (
        <Sheet center title={title(menu)} close={() => options(undefined)}>
          <div className="sheet-body stack">
            {lanes
              .filter((l) => l !== laneOf(menu))
              .map((l) => (
                <button className="secondary" key={l} onClick={() => move(menu, l)}>
                  {names[l]}
                  <ArrowRight />
                </button>
              ))}
          </div>
        </Sheet>
      )}
      {pending && (
        <Sheet center title={title(pending.card)} close={() => review(undefined)}>
          <div className="sheet-body stack">
            <p>{descriptions[pending.action]}</p>
            <div className="actions">
              <button className="secondary" onClick={() => review(undefined)}>
                {tr("Cancel")}
              </button>
              <button className="primary" onClick={apply}>
                {tr("Confirm", "确认")}
              </button>
            </div>
          </div>
        </Sheet>
      )}
      {target && (
        <Approval
          paper={target}
          close={() => choose(undefined)}
          add={(d) => {
            const paper = data.strategies.find(
              (s) => s.id === target.id && s.version === target.version,
            );
            if (
              paper &&
              transition(data, { kind: "paper", value: paper }, "live", isStock(paper.symbol)) ===
                "review"
            ) {
              commit(
                {
                  deployments: [
                    d,
                    ...data.deployments.map((x) =>
                      x.paperId === paper.id && !x.previewId ? { ...x, previewId: id() } : x,
                    ),
                  ],
                },
                "update",
                tr("Mainnet draft saved", "已保存实盘草稿"),
                d.name + " · Separate local copy. No order sent.",
                d.paperId,
              );
            }
            choose(undefined);
          }}
        />
      )}
    </div>
  );
}

export function LiveDetail({
  deployment: d,
  go,
}: Pick<BoardProps, "go"> & { deployment: Deployment }) {
  const tr = useText();
  return (
    <section className="card padded stack live-detail">
      <div className="line">
        <h1>{d.name}</h1>
        <span className="tag">
          {d.target === "mainnet"
            ? tr("Mainnet · Draft", "Mainnet · 实盘草稿")
            : tr("Legacy Testnet preview", "旧版 Testnet 预览")}
        </span>
      </div>
      {d.archived && <small>{tr("Archived", "已废弃")}</small>}
      <p>
        {tr(
          "No orders sent. Open the paper strategy for its backtest chart.",
          "未发送订单，可在原模拟策略中查看回测 K 线。",
        )}
      </p>
      <div className="summary">
        {[
          [tr("Version"), "v" + d.version],
          [tr("Created"), d.date],
          [tr("Exposure cap"), money(d.cap)],
          [tr("Per order"), money(d.limit)],
          [tr("Loss limit"), money(d.stop)],
          [tr("Validity"), tr(d.expiry)],
        ].map(([key, val]) => (
          <div key={key}>
            <span>{key}</span>
            {val}
          </div>
        ))}
      </div>
      <p className="hint">
        {tr("Local review only. No account or execution permissions are connected.")}
      </p>
      <div className="actions">
        <button className="secondary" onClick={() => go("strategy/" + d.paperId)}>
          <ArrowLeft />
          {tr("Paper trading")}
        </button>
      </div>
    </section>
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
    <Sheet title={tr("Review Mainnet draft", "复核实盘草稿 · Mainnet")} close={close}>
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
              target: "mainnet",
              active: false,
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
            {"Hyperliquid Mainnet"}
          </div>
          <div>
            <span>{tr("Account")}</span>
            {tr("Disconnected", "未连接")}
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
          <input
            required
            type="checkbox"
            checked={checked}
            onChange={(e) => check(e.target.checked)}
          />
          {tr(
            "I reviewed the limits. Save a local draft without enabling live trading.",
            "我已核对限额，仅保存本地草稿，不启用实盘。",
          )}
        </label>
        <div className="actions">
          <button className="secondary" type="button" onClick={close}>
            {tr("Cancel")}
          </button>
          <button disabled={!checked} className="primary">
            <Check />
            {tr("Save draft", "保存草稿")}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
