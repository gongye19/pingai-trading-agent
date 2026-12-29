"""Read tools shared by the main agent and the background idea checker.

Reads return data to the model and never change anything. Failures come back as an
error kind the model can explain. Each reply has a read budget, a time budget and a
smaller budget for paid searches.
"""

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic_ai import RunContext
from pydantic_ai.toolsets import FunctionToolset

from app.automation import alpha_vantage, sources
from app.contracts import Plan, Suggestion, Symbol
from app.conversation import controls, tools
from app.errors import Problem
from app.experiments import sandbox
from app.market import market_data, markets

TOOL_BUDGET = 20
SOFT_SECONDS = 45  # GLM can take 50 s to write a long answer; the run limit is 110 s.
# A GLM step took 19 s to ask for news on 3100, so a search offered with less time
# left lands past SOFT_SECONDS. Local tools stay offered until the limit itself.
HEADROOM = 20
LOCAL = frozenset({"analyze", "workspace_experiments"})
PAID_BUDGET = 5
BUDGET = {
    "error": "policy_blocked",
    "reason": "budget",
    "detail": "Tool or time budget for this reply is used up. Answer now with what "
    "you have and say what is missing.",
}
PAID = {
    "error": "policy_blocked",
    "reason": "limited",
    "detail": f"Paid search limit ({PAID_BUDGET} per reply) reached. Use free tools "
    "or answer with what you have.",
}
Interval = Literal["1m", "5m", "15m", "1h", "4h", "1d", "1w"]
History = Literal[
    "fills", "funding_payments", "orders", "open_orders", "fees", "portfolio"
]


@dataclass
class Deps:
    """One run in progress: its inputs, what tools read and what it created."""

    question: str
    owner: object = None
    session: str | None = None
    reads: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    plan: Plan | None = None
    plan_id: object = None
    suggestion: Suggestion | None = None
    memory_saved: dict | None = None
    answer: str = ""
    approval: dict | None = None
    reviewed_id: str | None = None
    local_only: bool = False
    workspace_experiments: dict | None = None
    control: controls.Request | None = None
    control_tried: bool = False  # The model called a control the server refused.
    decisions: list[dict] | None = None
    access: str | None = None
    calls: int = 0
    paid: int = 0
    budget: int | None = None  # None: the module defaults, read at call time.
    soft: float | None = None
    started: float = field(default_factory=time.monotonic)
    # Fetched closes by series name, so analyze() never needs numbers retyped.
    series: dict[str, list[float]] = field(default_factory=dict)
    # Successful reads by call, so a repeated search costs no time or money.
    seen: dict[tuple, dict] = field(default_factory=dict)
    # The conversation's pending idea check or backtest (tasks.Turn), if offered.
    task: object = None
    # The user's messages for a conditional order in this session, if any.
    # This session's earlier (question, answer) turns, oldest first.
    history: tuple = ()
    tracking_checked: bool = False
    # The reply is an ask_details question; the server wrote it.
    asked: bool = False
    # The previous single-symbol check this message asks again for another symbol.
    swap: dict | None = None
    # The swapped check this reply started or found running.
    swapped: dict | None = None
    # A swap call is under way, so a parallel second call starts nothing.
    swap_claimed: bool = False
    # A past buy's return or a swap: a question, so no trade, alert or task.
    no_action: bool = False
    # The missing-term form for an ask_details conditional order.
    form: dict | None = None
    # The user's resolved terms when a refused order alert still lacks some.
    unmet: dict | None = None
    # Tools that create or change something are offered, so model text is held
    # until the server has checked the reply.
    writes: bool = True
    stream_protocol: bool = False
    live_answer: bool = False
    review_failed: bool = False
    executed: bool = False  # An approved trade or start ran in this run.
    # Evidence fetched before the model for an opinion or a market worry.
    research: dict | None = None
    # The user's earlier messages, oldest first, ending with interrupted ones.
    said: tuple[str, ...] = ()
    # A windowed pass reads exactly the last `window` days, never a longer history.
    window: int | None = None
    pending: dict[tuple, asyncio.Task] = field(default_factory=dict)


def outside(deps, days):
    """The read reaches past this pass's window, or (for price history) misses it."""
    return {
        "error": "policy_blocked",
        "detail": f"This pass covers exactly the last {deps.window} days; {days} days "
        "is outside it. Use the window or answer with what you have.",
    }


def spent(deps, headroom=0):
    """Read budget used up: by count, or by time so the answer can still be written.
    With `headroom`, also when less than that many seconds of it remain."""
    soft = SOFT_SECONDS if deps.soft is None else deps.soft
    late = time.monotonic() - deps.started > soft - headroom
    return deps.calls >= (deps.budget or TOOL_BUDGET) or late


def failure(exc):
    if isinstance(exc, Problem):
        return {"error": exc.kind, "detail": exc.detail}
    if isinstance(exc, market_data.MissingData):
        return {"error": "data_issue", "detail": str(exc)}
    return {"error": "unavailable", "detail": "Source unreachable. Do not estimate."}


async def read(ctx: RunContext[Deps], fn, *args, paid=False):
    """Run a read tool; failures come back as a kind the model can explain."""
    deps = ctx.deps
    key = (fn, repr(args), paid)
    if key in deps.seen:
        return deps.seen[key]
    if key in deps.pending:
        # Cancelling a duplicate must not cancel the first caller's read.
        return await asyncio.shield(deps.pending[key])
    if spent(deps):
        return BUDGET
    deps.calls += 1
    if paid:
        deps.paid += 1
        if deps.paid > PAID_BUDGET:
            return PAID

    async def fetch():
        try:
            # No source's echoed request URL, with its apikey, reaches the model.
            data = alpha_vantage.scrubbed(await asyncio.to_thread(fn, *args))
        except Exception as exc:
            deps.access = getattr(exc, "access", deps.access)
            return alpha_vantage.scrubbed(failure(exc))
        deps.reads.append(data)
        deps.seen[key] = data
        return data

    # Register before yielding so concurrent duplicates consume one budget slot.
    deps.pending[key] = asyncio.create_task(fetch())
    try:
        return await deps.pending[key]
    finally:
        del deps.pending[key]


TOOLS = FunctionToolset()


@TOOLS.tool
async def quote(ctx: RunContext[Deps], symbol: Symbol) -> dict:
    """Current price: Hyperliquid Testnet mid for an exact coin (ETH, xyz:NVDA),
    otherwise Yahoo's latest price for any USD ticker (NVDA, XBI, ^NDX, ^VIX, ^TNX).
    Yahoo's may be delayed (priceType latest). When this host prefers Alpha Vantage,
    a US stock outside trading hours gets its last close (priceType close) and, with
    Premium, during trading its 15-minute delayed price (priceType delayed); both
    carry tradingDay, a date with no time of day.
    venue names the source used; fallbackReason says why Alpha Vantage was not."""
    return await read(ctx, tools.quote, symbol)


@TOOLS.tool
async def price_history(
    ctx: RunContext[Deps],
    symbol: Symbol,
    days: int | None = None,
    source: Literal["auto", "yahoo", "hyperliquid"] = "auto",
) -> dict:
    """Completed daily opens and closes over the last `days` calendar days (at most
    1095), oldest first. auto (default) for any USD ticker: Alpha Vantage first when
    this host prefers it and it covers the whole window, else Yahoo; yahoo only
    when the user named Yahoo; hyperliquid for an exact Testnet coin. venue and
    source name the one used, fallbackReason why Alpha Vantage was not.
    droppedRows lists days the source returned empty. The closes become the
    variable named seriesName in analyze: compute on that name, never retype them."""
    if days is None:
        days = ctx.deps.window or 30
    if ctx.deps.window and days != ctx.deps.window:
        return outside(ctx.deps, days)
    data = await read(ctx, tools.price_history, symbol, days, source)
    if "closes" not in data:
        return data
    name = data["seriesName"]
    ctx.deps.series[name] = data["closes"]
    return data | {
        "analyze": f"In analyze these closes are the variable {name}: pass "
        f"series=['{name}'] and use {name} in code. Never copy the numbers into code."
    }


@TOOLS.tool
async def search_symbols(ctx: RunContext[Deps], query: str) -> dict:
    """Tickers for a company, theme or ETF name (stocks, ETFs, indices, crypto):
    Alpha Vantage's US tickers when this host prefers it, else Yahoo's. Use it to
    find proxies; private companies have no ticker."""
    return await read(ctx, tools.search_symbols, query)


@TOOLS.tool
async def find_market(ctx: RunContext[Deps], query: str) -> dict:
    """Hyperliquid Testnet markets for a ticker: main perps, builder-deployed
    perps such as xyz:NVDA (stocks, indices, commodities) and spot, most traded
    first, with leverage, size decimals, isolated-only flag, mark and volume. Only
    to trade, track or quote there, or when asked whether it is listed; company
    research and valuation never need it. No match is an empty list."""
    return await read(ctx, markets.find, query)


@TOOLS.tool
async def market_snapshot(ctx: RunContext[Deps], coin: str) -> dict:
    """One Hyperliquid Testnet market by exact coin from find_market: mark,
    oracle, top of book, spread, mark/oracle gap, funding and open interest."""
    return await read(ctx, markets.market, coin)


@TOOLS.tool
async def candles(
    ctx: RunContext[Deps], coin: str, interval: Interval = "1d", bars: int = 30
) -> dict:
    """Hyperliquid Testnet OHLCV candles, oldest first, at most 500, plus a
    quality report: gaps, zero-volume bars and whether the last bar is open."""
    span = bars * markets.INTERVALS[interval] / 86400
    if ctx.deps.window and span > ctx.deps.window:
        return outside(ctx.deps, round(span))
    return await read(ctx, markets.candles, coin, interval, bars)


@TOOLS.tool
async def funding_history(ctx: RunContext[Deps], coin: str, hours: int = 72) -> dict:
    """Hourly funding for a Hyperliquid Testnet perp, at most 30 days, with the
    average and annualized rate. Positive means longs pay shorts."""
    if ctx.deps.window and hours > ctx.deps.window * 24:
        return outside(ctx.deps, round(hours / 24))
    return await read(ctx, markets.funding, coin, hours)


@TOOLS.tool
async def order_book(ctx: RunContext[Deps], coin: str, depth: int = 10) -> dict:
    """Resting Hyperliquid Testnet bids and asks, best first, at most 20 levels."""
    return await read(ctx, markets.book, coin, depth)


@TOOLS.tool
async def testnet_account(ctx: RunContext[Deps]) -> dict:
    """The user's bound Hyperliquid Testnet wallet: equity, available balance,
    positions, open orders and recent fills."""
    return await read(ctx, tools.account_view, ctx.deps.owner)


@TOOLS.tool
async def testnet_history(
    ctx: RunContext[Deps], kind: History, days: int = 7, dex: str = ""
) -> dict:
    """The user's Testnet account records: fills or funding_payments over `days`,
    historical orders, open_orders with trigger and TP/SL details (dex for builder
    perps such as xyz), fee rates and volume, or portfolio value history."""
    return await read(ctx, tools.testnet_history, ctx.deps.owner, kind, days, dex)


@TOOLS.tool
async def order_status(ctx: RunContext[Deps], oid: str) -> dict:
    """Status of one Testnet order by order id or client order id."""
    return await read(ctx, tools.order_status, ctx.deps.owner, oid)


@TOOLS.tool
async def workspace_records(ctx: RunContext[Deps]) -> dict:
    """This account's tracked tasks, research tasks, strategies and idea checks
    with ids, states and results, recent Testnet requests and notifications."""
    if ctx.deps.control:
        return {
            "source": "PingAI workspace",
            "items": [dict(r, id=r["target"]) for r in ctx.deps.control.jobs[:12]],
        }
    if ctx.deps.decisions is not None:
        # Restrict implicit follow-ups to the same snapshot as the visible references.
        rows = ctx.deps.decisions
        return {
            "source": "PingAI conversation",
            "items": [r for r in rows if r["kind"] != "trade"],
            "trades": [
                r | {"result": r["receipt"]} for r in rows if r["kind"] == "trade"
            ],
        }
    return await read(ctx, tools.records, ctx.deps.owner)


@TOOLS.tool
async def workspace_experiments(ctx: RunContext[Deps]) -> dict:
    """Review the current owner's recent completed ideas and backtests.
    Same bounded summary as context.workspaceExperiments. No new fetches."""
    return ctx.deps.workspace_experiments or {"error": "policy_blocked"}


@TOOLS.tool
async def experiment_ledger(ctx: RunContext[Deps], id: str) -> dict:
    """One of this account's strategy backtests by id (from context or records):
    plan, figures, data source, dropped rows and every dated entry and exit."""
    return await read(ctx, tools.experiment, ctx.deps.owner, id)


@TOOLS.tool
async def analyze(
    ctx: RunContext[Deps],
    code: str,
    data: dict[str, list[float]] | None = None,
    series: list[str] | None = None,
) -> dict:
    """Run a short Python calculation in a sandbox. Each price_history result is a
    variable named by its seriesName (GOOGL, s__GSPC): list it in `series` and use
    the name in code. Never copy fetched prices into code; pass other short number
    lists in data. Pure Python only: import math or statistics
    (statistics.correlation works; statistics.covariance is unsupported, so compute
    it by hand); no numpy, pandas, files or network.
    The last expression, or a final assignment, is returned with any print output.
    Use it for returns, volatility, drawdown, correlation or comparisons instead
    of mental arithmetic."""
    known = ctx.deps.series
    # A ticker for its series name: xyz:NVDA is xyz_NVDA, ^GSPC is s__GSPC.
    named = [n if n in known or not n else tools.series_name(n) for n in series or []]
    missing = [
        n for n, name in zip(series or [], named, strict=True) if name not in known
    ]
    if missing:
        return {
            "error": "invalid",
            "detail": f"Fetch these with price_history first: {', '.join(missing)}",
        }
    # A fetched series the code reads is passed even when `series` leaves it out.
    read_names = sandbox.names(code) - (data or {}).keys()
    used = [n for n in known if n in read_names]
    if known and pasted(code):
        return {
            "error": "invalid",
            "detail": "Do not copy prices into code. Fetched closes are already "
            f"variables: {', '.join(known)}. List them in series and use the names.",
        }
    inputs = {n: known[n] for n in used} | (data or {}) | {n: known[n] for n in named}
    if ctx.deps.window and (named or used):
        return await read(ctx, sandbox.analyze, code, inputs, True)
    return await read(ctx, sandbox.analyze, code, inputs)


def pasted(code):
    """Code carrying a column of numbers: prices retyped instead of named."""
    return len(re.findall(r"(?<![\w.])\d+\.\d+", code)) > 40


@TOOLS.tool
async def news(
    ctx: RunContext[Deps],
    query: str,
    source: Literal["auto", "Yahoo Finance", "Hacker News", "Alpha Vantage"] = "auto",
) -> dict:
    """Free recent headlines with links and dates for a ticker, company or theme.
    "Alpha Vantage" takes one US ticker as the query and adds that ticker's
    relevance and sentiment to each article. When it is not configured, set to
    earnings only, or fails, Yahoo Finance headlines come back instead, labelled
    as such. "auto", the default, is Alpha Vantage for one uppercase US ticker
    (NVDA) on a host with Alpha Vantage Premium, otherwise Yahoo Finance."""
    if source == "auto":
        text = query.strip()
        ticker = text.isascii() and text.isupper() and alpha_vantage.TICKER.match(text)
        first = ticker and await asyncio.to_thread(
            lambda: alpha_vantage.premium() and alpha_vantage.mode() == "full"
        )
        source = "Alpha Vantage" if first else "Yahoo Finance"
    if source != "Alpha Vantage":
        return await read(ctx, sources.headlines, query, source)
    if ctx.deps.window:  # A history check keeps its original sources.
        return await read(ctx, sources.headlines, query, "Yahoo Finance")
    gap = f"{alpha_vantage.SOURCE} is not configured."
    mode = await asyncio.to_thread(alpha_vantage.mode)
    if mode == "earnings":
        gap = f"{alpha_vantage.ONLY} These headlines carry no relevance or sentiment."
    elif mode:
        found = await read(ctx, alpha_vantage.news, query)
        if "error" not in found:
            return found
        gap = found["detail"]
    free = await read(ctx, sources.headlines, query, "Yahoo Finance")
    if "error" in free:
        return free | {"detail": f"{gap} {free['detail']}"}
    return free | {"source": "Yahoo Finance · free headlines", "gap": gap}


@TOOLS.tool
async def crypto_sentiment(ctx: RunContext[Deps], days: int = 30) -> dict:
    """Free daily Crypto Fear & Greed Index (0 extreme fear, 100 extreme greed)."""
    if ctx.deps.window and days > ctx.deps.window:
        return outside(ctx.deps, days)
    return await read(ctx, sources.crypto_sentiment, days)


@TOOLS.tool
async def defi_overview(ctx: RunContext[Deps]) -> dict:
    """Free DefiLlama snapshot: top chains by TVL and USD stablecoin supply now and
    30 days ago (a liquidity gauge for crypto)."""
    return await read(ctx, sources.defi_overview)


@TOOLS.tool
async def treasury_yields(ctx: RunContext[Deps]) -> dict:
    """Free latest US Treasury par yield curve (1 month to 30 years), with the
    previous day for comparison."""
    return await read(ctx, sources.treasury_yields)


@TOOLS.tool
async def web_search(ctx: RunContext[Deps], query: str) -> dict:
    """Paid (treg): web results with titles, links and snippets. Use for facts
    prices cannot show: company events, valuations, private-market news."""
    return await read(ctx, sources.web_search, query, paid=True)


@TOOLS.tool
async def news_search(ctx: RunContext[Deps], query: str) -> dict:
    """Paid (treg): recent news articles across publishers for a topic. When paid
    search is unavailable or used up, free Yahoo Finance headlines come back
    instead, labelled as such; do not retry it."""
    paid = None
    credentials = await asyncio.to_thread(sources.treg_credentials)
    if credentials and credentials[1]:
        paid = await read(ctx, sources.news_search, query, paid=True)
        if paid is not PAID and paid.get("error") != "unavailable":
            return paid
    # No paid search here or it failed: the free source, never a paid retry.
    free = await read(ctx, sources.headlines, query, "Yahoo Finance")
    if "error" in free:
        return free
    why = "used up" if paid is PAID else "unavailable"
    return free | {"source": f"Yahoo Finance · free headlines (paid news search {why})"}


@TOOLS.tool
async def x_posts(ctx: RunContext[Deps], query: str) -> dict:
    """Paid (treg): recent X posts for a query, for sentiment and breaking news."""
    return await read(ctx, sources.x_posts, query, paid=True)


@TOOLS.tool
async def search_trends(ctx: RunContext[Deps], keywords: list[str]) -> dict:
    """Paid (treg): Google Trends interest over time for up to 5 keywords."""
    return await read(ctx, sources.search_trends, keywords, paid=True)


@TOOLS.tool
async def fundamentals(ctx: RunContext[Deps], ticker: str) -> dict:
    """A US stock's fundamentals. With Alpha Vantage configured, free: company
    profile, valuation, margins, growth, analyst targets and the last four
    quarters' EPS against estimates. Otherwise, or when Alpha Vantage has nothing,
    paid (treg, Finnhub): P/E, margins, growth and 52-week range."""
    if ctx.deps.window:  # A history check keeps its original sources.
        return await read(ctx, sources.fundamentals, ticker, paid=True)
    alpha = await asyncio.to_thread(alpha_vantage.configured)
    gap = f"{alpha_vantage.SOURCE} is not configured."
    if alpha:
        found = await read(ctx, alpha_vantage.fundamentals, ticker)
        if "error" not in found:
            return found
        gap = found["detail"]
    credentials = await asyncio.to_thread(sources.treg_credentials)
    if not (credentials and credentials[1]):
        return {
            "error": "unavailable",
            "detail": f"{gap} treg is not configured either, so no fundamentals "
            "source answered. Say what is missing; do not estimate.",
        }
    paid = await read(ctx, sources.fundamentals, ticker, paid=True)
    if "error" in paid:
        return paid | ({"detail": f"{gap} {paid['detail']}"} if alpha else {})
    return paid | ({"gap": gap} if alpha else {})


# Once the budget is spent the model no longer sees read tools, so its next response
# is the answer instead of another slow round trip that only returns BUDGET.
def available(ctx, tool):
    # A symbol swap needs no reads; none also skips thinking.
    if ctx.deps.swap:
        return False
    if spent(ctx.deps, 0 if tool.name in LOCAL else HEADROOM):
        return False
    if ctx.deps.local_only and tool.name in {
        "workspace_records",
        "experiment_ledger",
        "workspace_experiments",
    }:
        return False
    if ctx.deps.workspace_experiments is not None:
        return tool.name in {"workspace_experiments", "analyze"}
    return tool.name != "workspace_experiments"


OPEN = TOOLS.filtered(available)
