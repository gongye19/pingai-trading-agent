import type { Candle, Fill } from "./candles";
import type { Asset, Data, Market, Rule, Strategy, Item } from "./demo";

export type Basis = "Previous close" | "5 sessions ago" | "20-session high" | "Session open";
export type Trial = {
  remote?: import("../api/research").Proposal;
  snapshot?: string;
  reportData?: import("../api/research").RunReport["data"];
  sessionId?: string;
  signalSource?: { id: string; version?: number; title: string; stamp?: string; run?: number };
  noteId?: string;
  archived?: boolean;
  id: string;
  parent?: string;
  idea: string;
  date: string;
  started?: number;
  state: "Running" | "Failed" | "Draft" | "Completed" | "Cancelled" | "Needs data";
  replies?: string[];
  evidence?: string;
  outcome?: string;
  result?: ReturnType<typeof simulate> & { candles?: Candle[] };
  recent?: ReturnType<typeof simulate> & { candles?: Candle[] };
  rule?: Rule;
  basis: Basis;
  window: number;
  hold: number;
  capital: number;
  crossing: boolean;
  assumptions: string;
  stock: boolean;
};
export type JobType = "social" | "news" | "price" | "custom";
export type Report = {
  version?: number;
  createdAt?: number;
  stamp: string;
  headline: string;
  text: string;
  sources: string[];
  result: string;
  prompt: string;
};
export type Job = {
  sessionId?: string;
  noteId?: string;
  market?: Market;
  id: string;
  title: string;
  prompt: string;
  type: JobType;
  active: boolean;
  frequency: string;
  time: string;
  zone: string;
  delivery: string;
  reports: Report[];
  version: number;
};
export type Deployment = {
  target?: "local" | "mainnet";
  previewId?: string;
  archived?: boolean;
  paperId: string;
  name: string;
  symbol: Asset;
  version: number;
  cap: number;
  limit: number;
  date: string;
  active: boolean;
  expiry: string;
  stop: number;
};
export type Paper = Strategy & { archived?: boolean; trialId?: string; capital?: number };
export type Studio = Omit<Data, "strategies"> & {
  paperOrders?: import("./accounts").Order[];
  watchSymbol?: Asset;
  // Tickers the person follows on Overview. Old example lists stay in `watch`, hidden.
  watchlist?: string[];
  notebookChats?: import("../knowledge/notebook").NotebookChats;
  sessions?: import("../chat/sessions").Session[];
  activeSession?: string;
  jobs: Job[];
  trials: Trial[];
  deployments: Deployment[];
  strategies: Paper[];
};
// Pass an updater when the change is computed after an await, so it applies to fresh state.
export type Commit = (
  changes: Partial<Studio> | ((prev: Studio) => Partial<Studio>),
  kind: "update" | "pause" | "signal" | "note",
  title: string,
  detail: string,
  strategy?: string,
  market?: Market,
) => void;
export const windows = [30, 180, 365, 1095];
export const periodName = (days: number) =>
  ({ 30: "30 days", 180: "6 months", 365: "1 year", 1095: "3 years" })[days] ?? days + " days";
export const bases: Basis[] = ["Previous close", "5 sessions ago", "20-session high", "Session open"];
export function trialTitle(trial: Trial) {
  return trial.rule?.name || trial.idea;
}
export function describe(t: Trial) {
  if (t.remote?.plan.mode === "python") return t.remote.plan.condition;
  if (!t.rule) return t.idea;
  const r = t.rule;
  return (
    r.symbol +
    " " +
    r.direction +
    " " +
    r.pct +
    "% vs. " +
    t.basis.toLowerCase() +
    " · " +
    (t.crossing ? "First crossing" : "Every qualifying close")
  );
}
// Rebuild only the chart from the same deterministic inputs. Old reports lack an exit ledger.
export function trialTape(t: Trial, short = false) {
  if (t.remote) {
    const run = short ? t.recent : t.result;
    if (!run) throw new Error("No historical report");
    return { run, candles: run.candles ?? [] };
  }
  const candles: Candle[] = [];
  const replay = simulate(t, short ? 30 : t.window, candles);
  const saved = short ? t.recent : t.result;
  if (
    saved &&
    (saved.exits !== replay.exits ||
      JSON.stringify(saved.fills) !== JSON.stringify(replay.fills) ||
      JSON.stringify(saved.points) !== JSON.stringify(replay.points) ||
      (saved.sales && JSON.stringify(saved.sales) !== JSON.stringify(replay.sales)))
  )
    return { run: saved, candles: [] };
  return { run: replay, candles };
}

export function newTrial(idea: string, stock: boolean): Trial {
  return {
    id: "",
    idea,
    date: "",
    state: "Draft",
    basis: "Previous close",
    window: 1095,
    hold: 20,
    capital: 10000,
    crossing: false,
    assumptions: "",
    stock,
  };
}

// Deterministic sample tape. Each horizon ends at the same point in the fixture.
// A decision at a close can only create a fill at a subsequent open.
// Trials are replaced on every change and never mutated, so the trial object is a
// safe cache key. Lists re-render often and would otherwise replay fixtures each time.
const replays = new WeakMap<Trial, ReturnType<typeof replay>>();
export function simulate(t: Trial, window = t.window, candles?: Candle[]) {
  if (window !== t.window || candles) return replay(t, window, candles);
  let result = replays.get(t);
  if (!result) replays.set(t, (result = replay(t, window)));
  return result;
}

// One publishable local experiment: finished, priced, with fills and not yet published.
// Historical (server) experiments go to forward tracking instead.
export function canPublish(t: Trial, strategies: Pick<Paper, "trialId">[]) {
  return (
    t.state === "Completed" &&
    !!t.rule &&
    !t.remote &&
    !t.archived &&
    !strategies.some((s) => s.trialId === t.id) &&
    (t.result ?? simulate(t)).fills.length > 0
  );
}

function replay(t: Trial, window: number, candles?: Candle[]) {
  if (t.remote) throw Error("Historical experiments require a server report");
  const r = t.rule;
  if (!r) throw Error("This research idea needs a price rule");
  const seed = Array.from(r.symbol).reduce((a, c) => a * 3 + c.charCodeAt(0), 0);
  const noise = (n: number) => {
    const x = Math.sin(n * 18.33 + seed) * 21762;
    return x - Math.floor(x);
  };
  let price = 100,
    cash = t.capital,
    peak = cash,
    drawdown = 0,
    priorHit = false,
    pending = false;
  const prices = [price],
    points = [0],
    fills: { day: number; price: number; amount: number }[] = [];
  const lots: { qty: number; day: number; entryDay: number }[] = [];
  const sales: { day: number; entryDay: number; price: number; quantity: number; amount: number }[] = [];
  let skipped = 0,
    exits = 0;
  for (let n = 0; n < 1120; n++) {
    const day = n - 1120 + window + 1;
    if (t.stock && n % 7 >= 5) {
      if (day > 0) points.push(points.at(-1)!);
      continue;
    }
    const session = prices.length;
    const open = price * (1 + (noise(n * 2) - 0.5) * 0.012);
    const trades: Fill[] = [];
    while (t.hold && lots.length && session - lots[0].day >= t.hold) {
      const lot = lots.shift()!;
      const sale = {
        day,
        entryDay: lot.entryDay,
        price: open,
        quantity: lot.qty,
        amount: lot.qty * open,
      };
      cash += sale.amount;
      sales.push(sale);
      trades.push({ side: "sell", ...sale });
      exits++;
    }
    if (pending && day > 0) {
      if (cash >= r.amount) {
        cash -= r.amount;
        lots.push({ qty: r.amount / open, day: session, entryDay: day });
        trades.push({
          side: "buy",
          price: open,
          quantity: r.amount / open,
          amount: r.amount,
          entryDay: day,
        });
        fills.push({ day, price: open, amount: r.amount });
      } else skipped++;
    }
    const ref =
      t.basis === "Session open"
        ? open
        : t.basis === "Previous close"
          ? price
          : t.basis === "5 sessions ago"
            ? prices.at(-5)
            : Math.max(...prices.slice(-20));
    price = open * (1 + (noise(n * 2 + 1) - 0.487) * 0.075);
    const change = ref ? 100 * (price / ref - 1) : 0;
    const hit = r.direction === "drops" ? change <= -r.pct : change >= r.pct;
    pending = day > 0 && hit && (!t.crossing || !priorHit);
    priorHit = hit;
    prices.push(price);
    if (day <= 0) continue;
    // Synthetic intraday extremes are visual only. Fills still use the next open.
    if (candles)
      candles.push({
        day,
        open,
        close: price,
        trades,
        high: Math.max(open, price) * (1 + noise(3000 + n * 2) * 0.014),
        low: Math.min(open, price) * (1 - noise(3001 + n * 2) * 0.014),
      });
    const equity = cash + lots.reduce((v, l) => v + l.qty * price, 0);
    peak = Math.max(peak, equity);
    drawdown = Math.max(drawdown, 100 * (1 - equity / peak));
    points.push(equity - t.capital);
  }
  return {
    net: points.at(-1)!,
    points,
    fills,
    sales,
    drawdown,
    skipped,
    exits,
    open: lots.length,
    pending,
  };
}

function exampleJobs(stock: boolean): Job[] {
  const topic = stock ? "AI infrastructure" : "digital assets";
  const social: Job = {
    id: "trends",
    title: stock ? "AI trends on X" : "Crypto trends on X",
    prompt:
      "Every morning, scan X for emerging " +
      topic +
      " topics. Group repeated posts, compare unique authors with last week and flag unusual activity.",
    type: "social",
    active: true,
    frequency: "Daily",
    time: "08:00",
    zone: "Hong Kong",
    delivery: "Only when the signal changes",
    version: 1,
    reports: [],
  };
  const news: Job = {
    ...social,
    id: "briefing",
    type: "news",
    title: stock ? "Earnings briefing" : "Protocol updates",
    prompt: stock
      ? "Every weekday, summarize earnings surprises across my watchlist and flag changes to management guidance."
      : "Summarize protocol releases for the assets on my watchlist and flag material changes.",
    frequency: "Weekdays",
    time: "09:30",
    zone: stock ? "New York" : "Hong Kong",
  };
  return [social, news].map((j) => ({
    ...j,
    reports: [
      sampleReport(j, stock, "Today · " + j.time),
      sampleReport(j, stock, "Previous run · " + j.time),
    ],
  }));
}
export function sampleReport(job: Job, stock: boolean, stamp: string): Report {
  const base = { stamp, prompt: job.prompt };
  if (job.type === "social") {
    const topic = stock ? "Data center power" : "Stablecoin payments";
    return {
      ...base,
      headline: topic + " is gaining attention",
      text: "42 distinct authors mentioned this topic in the sample, up from a seven-day median of 16. Reposts were excluded. This example illustrates a topic alert, not a trading instruction.",
      sources: [
        "Sample X feed · 68 posts in 24 hours",
        "42 unique authors · 7 comparison windows",
        "Illustrative threshold · 20 authors and 2× baseline",
      ],
      result: "2.6× baseline",
    };
  }
  if (job.type === "news")
    return {
      ...base,
      headline: stock ? "One guidance change to review" : "One protocol update to review",
      text: stock
        ? "The sample briefing flags higher capital spending guidance. Compare this with the prior quarter before drawing a conclusion."
        : "The sample release changes fee estimates. Review the timing before using this as a signal.",
      sources: ["Sample release · Current period", "Sample release · Previous period"],
      result: "1 update",
    };
  return {
    ...base,
    headline: "A source is needed",
    text: "Your instructions are saved. This local preview has no connected research provider for this task.",
    sources: [],
    result: "Needs data",
  };
}
export function prepare(base: Data, market: Market): Studio {
  const stock = market === "stocks";
  const trials: Trial[] = (stock ? ["GOOGL", "NVDA", "AAPL"] : ["ETH", "BTC", "SOL"]).map(
    (symbol, i) => {
      const rise = i === 1;
      const pct = rise ? 2 : 3;
      return {
        ...newTrial(
          "Buy " + symbol + " whenever it " + (rise ? "rises" : "drops") + " " + pct + "%.",
          stock,
        ),
        id: "sample-" + symbol,
        window: [1095, 365, 180][i],
        basis: bases[i],
        date: ["Dec 24", "Dec 22", "Dec 19"][i],
        state: "Completed",
        rule: {
          symbol: symbol as Asset,
          name: symbol + [" Dip study", " Momentum", " Pullback"][i],
          direction: rise ? "rises" : "drops",
          amount: 100,
          pct,
        },
      };
    },
  );
  trials.push({
    ...newTrial(
      stock
        ? "How does NVIDIA react to a surprise earnings beat?"
        : "Does ETH outperform after a network upgrade?",
      stock,
    ),
    date: "Dec 16",
    id: "open-question",
    state: "Draft",
  });
  return { ...base, trials, jobs: exampleJobs(stock), deployments: [] };
}

// Apply only the follow-up choices the offline preview recognizes. Anything
// else stays visible for the user to resolve instead of inventing a result.
export function refine(t: Trial, text: string) {
  const change: Partial<Trial> = {};
  if (/previous close|yesterday|昨天|前一交易日|昨日|昨收|前收/i.test(text)) change.basis = "Previous close";
  if (/5 (days|sessions) ago|5 ?(个)?(交易日|天)前|五天前/i.test(text)) change.basis = "5 sessions ago";
  if (/20.(session|day) high|\brecent high\b|高点/i.test(text)) change.basis = "20-session high";
  if (/session open|开盘/i.test(text)) change.basis = "Session open";
  if (/30 ?(days|天)/i.test(text)) change.window = 30;
  if (/6 ?(months|个月)|半年/i.test(text)) change.window = 180;
  if (/1 ?(year|年)|一年/i.test(text)) change.window = 365;
  if (/3 ?(years|年)|三年/i.test(text)) change.window = 1095;
  if (/first crossing|首次穿越/i.test(text)) change.crossing = true;
  if (/every qualifying|每次都/i.test(text)) change.crossing = false;
  const hold = text.match(/(?:hold(?: for)?|持有) *(5|20|60)(?: ?天| ?sessions?| ?days?)/i);
  if (hold) change.hold = +hold[1];
  const amount = text.match(/(?:buy *[$]|每次买入|每笔|买入) *([0-9]+(?:[.][0-9]{1,2})?)/i);
  if (amount && Number(amount[1]) >= 1 && t.rule) change.rule = { ...t.rule, amount: Number(amount[1]) };
  if (!Object.keys(change).length) return null;
  return { ...t, ...change, replies: [...(t.replies ?? []), text] };
}
export function outcomeStats(input: string) {
  if (!input.trim()) return;
  const fields = input.trim().split(/[,，、\s]+/);
  if (fields.some((s) => !/^[-+]?\d+(?:\.\d+)?%?$/.test(s))) return;
  const values = fields.map((s) => Number(s.replace("%", "")));
  if (values.some((v) => !Number.isFinite(v) || v < -100 || v > 100000)) return;
  return {
    count: values.length,
    mean: values.reduce((a, b) => a + b, 0) / values.length,
    positive: (100 * values.filter((x) => x > 0).length) / values.length,
  };
}

// Only the demo clock is simulated. Results always come from replaying the confirmed inputs.
export const duration = 6500;
// The event keeps ISO time; `trial.date` stays the display label chosen by the caller.
export function changeRun(data: Studio, trial: Trial): Studio {
  const old = data.trials.find((t) => t.id === trial.id);
  if (old && old.state !== "Running" && old.state !== "Draft" && old.state !== "Needs data") return data;
  const event: Item = {
    id: "run-" + trial.id + "-" + trial.state,
    time: new Date().toISOString(),
    kind: "update",
    area: "Experiments",
    actor: trial.state === "Running" || trial.state === "Cancelled" ? "user" : "system",
    seen: true,
    title: "Experiment · " + trial.state,
    detail: trial.idea,
  };
  return {
    ...data,
    trials: [trial, ...data.trials.filter((t) => t.id !== trial.id)],
    events: [event, ...data.events],
  };
}
export function settle(data: Studio, at: number, stamp: string) {
  let next = data;
  for (const t of data.trials) {
    if (t.remote || t.state !== "Running" || at < (t.started ?? 0) + duration) continue;
    try {
      if (!t.rule) throw new Error("Missing rule");
      next = changeRun(
        next,
        {
          ...t,
          state: "Completed",
          date: stamp,
          result: simulate(t),
          recent: t.window !== 30 ? simulate(t, 30) : undefined,
        },
      );
    } catch {
      next = changeRun(next, { ...t, state: "Failed", date: stamp });
    }
  }
  return next;
}
export function paperLimits(text: string) {
  const read = (re: RegExp) => {
    const v = text.match(re)?.[1];
    return v ? Number(v.replaceAll(",", "")) : undefined;
  };
  return {
    capital: read(/(?:本金|资金|capital|budget)\s*(?:of|为|是)?\s*[$￥]?([\d,.]+)/i),
    amount: read(/(?:每次(?:买入|买)?|每笔|per trade|buy|order size)\s*[$￥]?([\d,.]+)/i),
  };
}
