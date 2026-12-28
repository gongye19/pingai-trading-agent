"""Read-only price charts and market search for the Overview watchlist.

Plain tickers chart from Yahoo Finance's free chart. When this host prefers Alpha
Vantage (ALPHA_VANTAGE_PRICES=1), 90D and 5Y charts of plain US tickers, and 90D of
USD crypto, come from it instead whenever it covers the whole range; any other case
is Yahoo's, with fallbackReason saying why. Entries named hl:<coin> chart from
Hyperliquid Testnet candles and are found through its cached market directory.
A Yahoo chart past its refresh time is served at once, flagged when it is stale, while
one background read renews it, so one slow ticker never holds up the page.
Every value comes from the source as returned: incomplete or inconsistent bars are
dropped, never filled, and nothing is sampled or invented. No account, order or model
is involved.
"""

import re
import time
from collections import OrderedDict, deque
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from datetime import time as clock_time
from decimal import Decimal, InvalidOperation
from threading import Lock
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.contracts import CRYPTO
from app.errors import (
    DataIssue,
    Invalid,
    NotFound,
    Problem,
    Unavailable,
    VenueUnsupported,
)
from app.market import alpha_prices, markets

router = APIRouter()
SOURCE = "Yahoo Finance"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
TICKER = re.compile(r"^\^?[A-Z0-9][A-Z0-9.=\-]{0,14}$")
# A Hyperliquid watchlist entry: hl: plus the exact, case-sensitive coin.
TESTNET = re.compile(r"^hl:[A-Za-z0-9@][A-Za-z0-9:/._-]{0,39}$")
QUERY = re.compile(r"^[A-Za-z0-9 .:/@_-]{1,40}$")
MATCHES = 20
Range = Literal["1D", "7D", "30D", "90D", "5Y"]
# Yahoo bar size, look-back in days (None: the latest session) and cache seconds.
WINDOWS: dict[str, tuple[str, int | None, int]] = {
    "1D": ("5m", None, 60),
    "7D": ("30m", 7, 300),
    "30D": ("60m", 30, 300),
    "90D": ("1d", 90, 900),
    "5Y": ("1wk", 5 * 365, 3600),
}
# Hyperliquid candle size and count per range, each within one candleSnapshot.
CANDLES: dict[str, tuple[str, int]] = {
    "1D": ("5m", 288),
    "7D": ("1h", 168),
    "30D": ("4h", 180),
    "90D": ("1d", 90),
    "5Y": ("1w", 260),
}
# Chart loads per minute. Each candleSnapshot weighs about 25 of the 1200 per minute
# that Hyperliquid allows this server, so watchlists leave room for agent and trades.
BUDGET = 20
_loads: deque[float] = deque()
_budget = Lock()
# Yahoo reads. Past its range's cache time a chart is still served while one
# background read renews it: as current for GRACE seconds, then flagged stale for
# up to HOLD seconds, never longer. A ticker or currency Yahoo refuses answers
# again for REFUSED seconds. Other failures are shared only with callers waiting
# on the same read, so a retry asks Yahoo again.
GRACE = 120
HOLD = 900
REFUSED = 300
TIMEOUT = httpx.Timeout(4.0, connect=2.0)
KEPT = 500  # Most charts and refusals held at once; the oldest goes first.
clock = time.monotonic
# key: (monotonic time kept, a chart or a refusal as (error class, detail)).
_kept: OrderedDict[str, tuple[float, "Chart | tuple[type[Problem], str]"]] = (
    OrderedDict()
)
_reading: dict[str, Future] = {}
_queued: set[str] = set()  # Keys with a background read waiting or running.
_kept_lock = Lock()
_refresher = ThreadPoolExecutor(max_workers=4, thread_name_prefix="yahoo-chart")


class Point(BaseModel):
    t: datetime
    price: Decimal  # Close
    open: Decimal
    high: Decimal
    low: Decimal


class Chart(BaseModel):
    symbol: str  # As requested: a Yahoo ticker or hl:<coin>.
    name: str
    venue: Literal["yahoo", "alpha-vantage", "hyperliquid-testnet"]
    market: Literal["stocks", "crypto", "perp", "spot"]
    range: Range
    interval: str  # Bar size: 5m, 30m, 60m, 1d or 1wk; Testnet 5m, 1h, 4h, 1d or 1w.
    currency: str  # USD on Yahoo; the collateral or quote token on Testnet, e.g. USDC.
    source: str
    asOf: datetime
    price: Decimal
    previousClose: Decimal | None
    change: Decimal
    changePct: float
    # The bars' own open, highest high and lowest low over the range.
    open: Decimal
    high: Decimal
    low: Decimal
    points: list[Point]  # Bar closes.
    dropped: int  # Bars left out because they were empty or inconsistent.
    # When this server read the chart from Yahoo; null for Testnet charts.
    fetchedAt: datetime | None = None
    # True when this is an older Yahoo copy served while a fresh read is pending
    # or failing: show it as not current. asOf stays the source's own time.
    stale: bool = False
    # Why a host preferring Alpha Vantage shows Yahoo here: no_access, limit,
    # unavailable, out_of_date, incomplete, split, unsupported_symbol or no_data.
    fallbackReason: str | None = None
    # close: completed daily or weekly bars. delayed: Alpha Vantage's 15-minute
    # delayed stock bars. latest: everything else; Yahoo's may itself be delayed.
    priceType: Literal["latest", "close", "delayed"] = "latest"


class Listing(BaseModel):
    id: str  # The watchlist entry and chart symbol, hl:<coin>.
    coin: str  # Exact Hyperliquid coin, e.g. xyz:NVDA, kPEPE, PURR/USDC or @107.
    name: str  # The coin for perps, base/quote for spot.
    kind: Literal["perp", "spot"]
    dex: str  # main, a builder-deployed dex such as xyz, or spot.
    quote: str  # Collateral for perps, quote token for spot.
    maxLeverage: int | None
    isolatedOnly: bool


class Search(BaseModel):
    query: str
    source: str
    markets: list[Listing]  # Best match first, never delisted markets.
    more: int  # Further matches left out; type more to narrow.


def number(value):
    try:
        out = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return out if out.is_finite() and out > 0 else None


def fetch(ticker, window):
    try:
        response = httpx.get(
            URL + ticker,
            params=window,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise Unavailable(f"{SOURCE} unreachable") from exc
    if response.status_code == 404:
        raise NotFound(f"{SOURCE} has no chart for {ticker}")
    if response.status_code == 429:
        raise Unavailable(f"{SOURCE} rate limit. Retry in about a minute.")
    if response.is_error:
        raise Unavailable(f"{SOURCE} returned an error")
    try:
        payload = response.json()
    except ValueError:
        raise DataIssue(f"{SOURCE} returned an unreadable chart") from None
    try:
        return payload["chart"]["result"][0]
    except (LookupError, TypeError):
        raise NotFound(f"{SOURCE} has no chart for {ticker}") from None


def moment(value):
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    try:
        return datetime.fromtimestamp(value, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def clean(rows):
    """(time, open, high, low, close) for complete, consistent bars in time order,
    and how many were left out."""
    kept, total = [], 0
    for t, *prices in rows:
        total += 1
        o, h, low, c = (number(p) for p in prices)
        if (
            t
            and None not in (o, h, low, c)
            and low <= min(o, c) <= max(o, c) <= h
            and (not kept or t > kept[-1][0])
        ):
            kept.append((t, o, h, low, c))
    return kept, total - len(kept)


def bars(data):
    try:
        stamps = data.get("timestamp") or []
        quote = (data.get("indicators") or {}).get("quote") or [{}]
        columns = [quote[0].get(k) or [] for k in ("open", "high", "low", "close")]
    except (AttributeError, LookupError, TypeError):
        raise DataIssue(f"{SOURCE} returned an unreadable chart") from None
    if not isinstance(stamps, list) or any(
        not isinstance(c, list) or len(c) != len(stamps) for c in columns
    ):
        raise DataIssue(f"{SOURCE} returned an unreadable chart")
    return clean(
        (moment(stamp), *(column[i] for column in columns))
        for i, stamp in enumerate(stamps)
    )


def parse(symbol, period, data):
    meta = data.get("meta") if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        raise DataIssue(f"{SOURCE} returned an unreadable chart")
    if meta.get("currency") != "USD":
        raise Invalid(f"{symbol} is not quoted in USD")
    rows, dropped = bars(data)
    if not rows:
        raise NotFound(f"{SOURCE} returned no prices for {symbol} in {period}")
    price = number(meta.get("regularMarketPrice")) or rows[-1][4]
    previous = number(meta.get("chartPreviousClose") or meta.get("previousClose"))
    base = previous if period == "1D" and previous else rows[0][4]
    name = meta.get("longName") or meta.get("shortName")
    return Chart(
        symbol=symbol,
        name=name if isinstance(name, str) and name.strip() else symbol,
        venue="yahoo",
        market="crypto" if meta.get("instrumentType") == "CRYPTOCURRENCY" else "stocks",
        range=period,
        interval=WINDOWS[period][0],
        currency="USD",
        source=SOURCE,
        asOf=moment(meta.get("regularMarketTime")) or rows[-1][0],
        price=price,
        previousClose=previous,
        change=price - base,
        changePct=round(float((price - base) * 100 / base), 2),
        open=rows[0][1],
        high=max(r[2] for r in rows),
        low=min(r[3] for r in rows),
        points=[
            Point(t=r[0], open=r[1], high=r[2], low=r[3], price=r[4]) for r in rows
        ],
        dropped=dropped,
    )


def spend():
    """Count one Hyperliquid chart load, refusing it past the per-minute budget."""
    now = time.monotonic()
    with _budget:
        while _loads and _loads[0] <= now - 60:
            _loads.popleft()
        if len(_loads) >= BUDGET:
            raise Unavailable(
                f"{markets.SOURCE} chart limit reached. Retry in about a minute."
            )
        _loads.append(now)


def listed(coin):
    """The live directory row for an exact coin. Case matters: kPEPE is not KPEPE."""
    row = next((r for r in markets.directory() if r["coin"] == coin), None)
    if not row or row["delisted"]:
        raise VenueUnsupported(f"{markets.SOURCE} lists no live market {coin}")
    return row


def label(row):
    return f"{row['base']}/{row['quote']}" if row["kind"] == "spot" else row["coin"]


def testnet_chart(symbol, period):
    coin = symbol.removeprefix("hl:")
    interval, count = CANDLES[period]

    def load():
        row = listed(coin)
        spend()
        data = markets.candles(coin, interval, count)
        rows, dropped = clean(
            (datetime.fromisoformat(c["t"]), c["open"], c["high"], c["low"], c["close"])
            for c in data["candles"]
        )
        if not rows:
            raise NotFound(f"{markets.SOURCE} has no prices for {coin} in {period}")
        # Trading never closes, so every range compares with its first bar's open.
        price, base = rows[-1][4], rows[0][1]
        end = rows[-1][0] + timedelta(seconds=markets.INTERVALS[interval])
        return Chart(
            symbol=symbol,
            name=label(row),
            venue="hyperliquid-testnet",
            market=row["kind"],
            range=period,
            interval=interval,
            currency=row.get("collateral") or row.get("quote") or "USDC",
            source=data["source"],
            asOf=min(end, datetime.now(UTC)),
            price=price,
            previousClose=None,
            change=price - base,
            changePct=round(float((price - base) * 100 / base), 2),
            open=base,
            high=max(r[2] for r in rows),
            low=min(r[3] for r in rows),
            points=[
                Point(t=r[0], open=r[1], high=r[2], low=r[3], price=r[4]) for r in rows
            ],
            dropped=dropped,
        )

    return markets.cached(f"chart:{symbol}:{period}", WINDOWS[period][2], load)


def chart(symbol: str, period: str) -> Chart:
    symbol = symbol.strip()
    if symbol.startswith("hl:"):
        if not TESTNET.match(symbol):
            raise Invalid("Use a Hyperliquid Testnet market from search")
        return testnet_chart(symbol, period)
    symbol = symbol.upper()
    if not TICKER.match(symbol):
        raise Invalid("Use a Yahoo Finance ticker such as NVDA, BTC or ^NDX")
    interval, days, seconds = WINDOWS[period]
    ticker = symbol + "-USD" if symbol in CRYPTO else symbol
    alpha = alpha_prices.enabled()

    def load():
        missed = None
        if alpha:
            try:
                return alpha_chart(symbol, period)
            except alpha_prices.Fallback as exc:
                missed = exc.reason
        window = {"interval": interval}
        if days is None:
            window["range"] = "1d"
        else:
            now = int(time.time())
            window |= {"period1": now - days * 86400, "period2": now}
        chart = parse(symbol, period, fetch(ticker, window))
        return chart.model_copy(
            update={"fetchedAt": datetime.now(UTC), "fallbackReason": missed}
        )

    # A host that prefers Alpha Vantage keeps its own copies.
    key = f"{ticker}:{period}"
    if alpha:
        key += ":premium" if alpha_prices.premium() else ":alpha"
    return kept_chart(symbol, key, seconds, load)


def alpha_chart(symbol, period):
    """A chart wholly from Alpha Vantage, or Fallback: 90D daily and 5Y weekly
    closes, and with Premium 1D, 7D and 30D intraday bars timed as sent."""
    market = "crypto" if alpha_prices.asset(symbol) in CRYPTO else "stocks"
    if period in alpha_prices.INTRADAY:
        data = alpha_prices.intraday(symbol, period)
        rows = [(r[0].astimezone(UTC), *r[1:]) for r in data["bars"]]
        previous = data["previousClose"]
        kind = data["priceType"]
        base = previous if period == "1D" and previous else rows[0][4]
        return alpha_built(
            symbol, period, market, rows, rows[-1][0], previous, base, kind, 0
        )
    if period == "90D":
        data = alpha_prices.bars(symbol, WINDOWS[period][1])
        zone, rows = data["zone"], data["bars"]
    else:
        data = alpha_prices.weekly(symbol, WINDOWS[period][1])
        zone, rows = alpha_prices.NEW_YORK.key, data["bars"]
    local = alpha_prices.ZoneInfo(zone)
    last = data.get("last", rows[-1][0])  # The last trading day, not a week's first.
    # A US session closes at 16:00 New York; a crypto day at the next UTC midnight.
    close = (
        datetime.combine(last + timedelta(days=1), clock_time(), local)
        if zone == "UTC"
        else datetime.combine(last, clock_time(16), local)
    )
    rows = [
        (datetime.combine(r[0], clock_time(), local).astimezone(UTC), *r[1:])
        for r in rows
    ]
    return alpha_built(
        symbol,
        period,
        market,
        rows,
        close.astimezone(UTC),
        None,
        rows[0][4],
        "close",
        len(data["dropped"]),
    )


def alpha_built(symbol, period, market, rows, as_of, previous, base, kind, dropped):
    price = rows[-1][4]
    return Chart(
        symbol=symbol,
        name=symbol,
        venue=alpha_prices.VENUE,
        market=market,
        range=period,
        interval=WINDOWS[period][0],
        currency="USD",
        source=alpha_prices.SOURCE,
        asOf=as_of,
        price=price,
        previousClose=previous,
        change=price - base,
        changePct=round(float((price - base) * 100 / base), 2),
        open=rows[0][1],
        high=max(r[2] for r in rows),
        low=min(r[3] for r in rows),
        points=[
            Point(t=r[0], open=r[1], high=r[2], low=r[3], price=r[4]) for r in rows
        ],
        dropped=dropped,
        fetchedAt=datetime.now(UTC),
        priceType=kind,
    )


def again(exc):
    """A fresh copy of a shared failure for this caller."""
    return type(exc)(exc.detail) if isinstance(exc, Problem) else exc


def read_once(key, load):
    """Read key unless a read of it is already running; every waiter gets its answer."""
    with _kept_lock:
        task = _reading.get(key)
        mine = task is None
        if mine:
            task = _reading[key] = Future()
    if not mine:
        try:
            return task.result()
        except Problem as exc:
            raise again(exc) from None
    try:
        chart = load()
    except BaseException as exc:
        if isinstance(exc, (NotFound, Invalid)):
            keep(key, (type(exc), exc.detail))
        task.set_exception(exc)
        raise
    else:
        keep(key, chart)
        task.set_result(chart)
        return chart
    finally:
        with _kept_lock:
            _reading.pop(key, None)


def keep(key, value):
    with _kept_lock:
        _kept.pop(key, None)
        _kept[key] = (clock(), value)
        while len(_kept) > KEPT:
            _kept.popitem(last=False)


def renew(key, load):
    try:
        read_once(key, load)
    except Exception:
        pass  # The kept copy stays until HOLD runs out; the next request tries again.
    finally:
        with _kept_lock:
            _queued.discard(key)


def kept_chart(symbol, key, seconds, load):
    """The chart for key as `symbol` asked for it: BTC and BTC-USD share one read."""
    with _kept_lock:
        hit = _kept.get(key)
    if hit:
        age, value = clock() - hit[0], hit[1]
        if isinstance(value, tuple):
            if age < REFUSED:
                kind, detail = value
                raise kind(detail)
        elif age < seconds:
            return value.model_copy(update={"symbol": symbol})
        elif age < seconds + HOLD:
            with _kept_lock:
                queue = key not in _queued and key not in _reading
                if queue:
                    _queued.add(key)
            if queue:
                _refresher.submit(renew, key, load)
            stale = age > seconds + GRACE
            return value.model_copy(update={"symbol": symbol, "stale": stale})
    return read_once(key, load).model_copy(update={"symbol": symbol})


# An exact stock ticker may match several builder markets with no recent
# trades. Only break those ties. Partial input stays directory-only.
_context_pool = ThreadPoolExecutor(max_workers=6)
_context_loads: deque[float] = deque()


def _recent_activity(row):
    def load():
        now = time.monotonic()
        with _budget:
            while _context_loads and _context_loads[0] <= now - 60:
                _context_loads.popleft()
            if len(_context_loads) >= markets.MAX_DEXES:
                raise Unavailable("Market ranking budget reached")
            _context_loads.append(now)
        return markets.contexts(row["dex"])

    try:
        contexts = markets.cached("watch-volume:" + row["dex"], 180, load)
        value = markets.number(contexts.get(row["coin"], {}).get("dayNtlVlm"))
        return value if value and value.is_finite() and value > 0 else 0
    except (Unavailable, ValueError, TypeError, AttributeError, KeyError):
        return 0


def _rank_active(found):
    # Do not delay direct coin lookups, e.g. BTC, to rank other venues.
    if not found or found[0][0][0] == 0:
        return
    ties = [row for (tier, place, *_), row in found if tier == 1 and place == 1]
    if len(ties) < 2:
        return
    pending = {
        _context_pool.submit(_recent_activity, row): row["coin"]
        for row in ties[: markets.MAX_DEXES]
    }
    done, _ = wait(pending, timeout=1.5)
    volume = {pending[task]: task.result() for task in done}
    found.sort(key=lambda pair: (pair[0][:2], -volume.get(pair[1]["coin"], 0)))


def search(query: str) -> Search:
    q = query.strip()
    if not QUERY.match(q):
        raise Invalid("Search with letters, digits, spaces or . : / @ _ -")
    key, words = q.upper(), q.upper().split()

    def tier(row):
        coin, name, base = row["coin"].upper(), label(row).upper(), row["base"].upper()
        if key in (coin, name):
            return 0
        if key == base:
            return 1
        if any(s.startswith(key) for s in (coin, name, base)):
            return 2
        text = " ".join((coin, name, row["dex"].upper()))
        if len(key) >= 2 and all(w in text for w in words):
            return 3
        return None

    found = []
    for row in markets.directory():
        if row["delisted"] or not TESTNET.match("hl:" + row["coin"]):
            continue
        rank = tier(row)
        if rank is not None:
            place = 2 if row["kind"] == "spot" else row["dex"] != "main"
            found.append(((rank, place, len(label(row)), label(row)), row))
    found.sort(key=lambda pair: pair[0])
    _rank_active(found)
    return Search(
        query=q,
        source=markets.SOURCE,
        markets=[
            Listing(
                id="hl:" + row["coin"],
                coin=row["coin"],
                name=label(row),
                kind=row["kind"],
                dex=row["dex"],
                quote=row.get("collateral") or row.get("quote") or "",
                maxLeverage=row.get("maxLeverage"),
                isolatedOnly=bool(row.get("isolatedOnly")),
            )
            for _, row in found[:MATCHES]
        ],
        more=max(0, len(found) - MATCHES),
    )


@router.get("/market/chart")
def market_chart(
    symbol: Annotated[str, Query(min_length=1, max_length=43)],
    range: Range = "1D",
) -> Chart:
    """Bar closes for one watchlist entry over a range, oldest first.

    A plain ticker charts from Yahoo Finance: 1D is the latest session compared with
    the previous close, other ranges compare with their first close. fetchedAt is
    when this server read it; stale is true for an older copy served while a fresh
    read is pending or failing, at most 15 minutes past its refresh time.
    A local host with ALPHA_VANTAGE_PRICES=1 charts 90D and 5Y of plain US tickers,
    and 90D of USD crypto (BTC or BTC-USD), from Alpha Vantage (venue alpha-vantage)
    when it covers the whole range: price is the last completed close (priceType
    close), asOf the regular 16:00 close and previousClose null. With
    ALPHA_VANTAGE_PREMIUM=1 too, daily bars are split-adjusted, 5Y is weekly bars
    built from them, and 1D, 7D and 30D of US stocks are 15-minute delayed bars
    (priceType delayed), 1D of crypto its latest 5-minute bars (priceType latest);
    asOf is the last bar's time as sent and 1D previousClose the prior session's
    regular last bar, else null. Otherwise the chart is Yahoo's (priceType latest)
    with fallbackReason: no_access, limit, unavailable, out_of_date, incomplete,
    split, unsupported_symbol or no_data.
    hl:<coin> charts from Hyperliquid Testnet candles and compares with the range's
    first open.
    Errors: 422 for an unsupported ticker, currency or market, 404 when the source has
    no prices, 503 when it is unreachable, rate limited, over this server's
    Hyperliquid chart budget or its reply is unreadable."""
    return chart(symbol, range)


@router.get("/market/search")
def market_search(q: Annotated[str, Query(min_length=1, max_length=40)]) -> Search:
    """Hyperliquid Testnet markets matching the text, best first: exact coin, exact
    base, prefix, then every word contained. Main-dex perps rank before builder-deployed
    perps such as xyz:NVDA, then spot. Reads the directory cached for 10 minutes, and
    checks trading activity for ambiguous exact tickers. Returns 200 with an
    empty list when nothing matches, 422 for
    other characters, 503 when the directory is unreachable or rate limited."""
    return search(q)
