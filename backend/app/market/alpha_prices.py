"""Alpha Vantage first for research prices, only when this host turns it on.

ALPHA_VANTAGE_PRICES=1 with a key (local hosts only) lets the agent's quote, price
history and ticker search, and the Overview's 90D and 5Y charts, read Alpha Vantage
before Yahoo Finance. Each read returns Alpha Vantage's own rows or raises Fallback
with a reason code; the caller then answers wholly from Yahoo Finance, never a mix.
Backtests, strategies, alerts and anything on Hyperliquid Testnet never come here.

Only what this key serves is asked: daily (compact, about 100 sessions) and weekly
adjusted bars for plain US tickers, daily USD bars for crypto, the latest close and
symbol search. A close is never passed off as a live price, a range the rows do not
fully cover is not answered, and a split inside the range sends it to Yahoo, whose
bars are split-adjusted.
"""

import time as clock
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from threading import Lock
from zoneinfo import ZoneInfo

import httpx

from app.automation import alpha_vantage
from app.contracts import CRYPTO
from app.errors import Problem
from app.market import markets

SOURCE = alpha_vantage.SOURCE
VENUE = "alpha-vantage"
TIMEOUT = httpx.Timeout(4.0, connect=2.0)  # Yahoo must still fit after a miss.
NEW_YORK = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
OPEN, CLOSED = time(9, 30), time(16, 15)  # A US close is final a little after 16:00.
KEEP = {"daily": 3600, "weekly": 21600, "search": 86400, "quote": 900}
FAILED = 60  # Seconds a failed read is answered from memory instead of asked again.
KEPT = 300  # Most replies and failures held at once; the oldest goes first.
# Widest gap between neighbouring bars: a long weekend with a holiday for US
# sessions, none for crypto, a holiday week for weekly bars; and the oldest the
# last bar may be.
SPACING = {"stock": 5, "crypto": 1, "weekly": 10}
FRESH = {"stock": 6, "crypto": 2, "weekly": 10}
# A day-over-day gap this large in raw bars is taken as a split, not a move.
GAP = (Decimal("0.55"), Decimal("1.8"))
# Between weekly bars the adjusted/raw ratio moves a little for dividends and by
# the split factor for a split.
RATIO = (Decimal("0.7"), Decimal("1.43"))
REASONS = (
    "no_access",
    "limit",
    "unavailable",
    "out_of_date",
    "incomplete",
    "split",
    "unsupported_symbol",
    "no_data",
)


class Fallback(Exception):
    """Alpha Vantage cannot answer this read; use Yahoo Finance for all of it."""

    def __init__(self, reason, detail):
        super().__init__(detail)
        self.reason = reason if reason in REASONS else "unavailable"
        self.detail = detail


# key: (monotonic expiry, ("ok", value) or ("failed", reason, detail)). A failure
# keeps only its code and text, never the exception.
_kept: OrderedDict[str, tuple[float, tuple]] = OrderedDict()
_gates: dict[str, Lock] = {}
_kept_lock = Lock()


def enabled():
    return alpha_vantage.prices()


def reset():
    """Forget kept replies, failures, calls and pauses. Tests only."""
    with _kept_lock:
        _kept.clear()
    alpha_vantage.reset()


def opened(entry):
    if entry[0] == "failed":
        raise Fallback(entry[1], entry[2])
    return entry[1]


def remembered(key, seconds, load):
    """load() once however many callers miss together. A reply is kept `seconds`,
    a failure FAILED seconds, so a failing source is asked once, not per caller."""
    with _kept_lock:
        hit = _kept.get(key)
        if hit and hit[0] > clock.monotonic():
            return opened(hit[1])
        gate = _gates.setdefault(key, Lock())
    with gate:
        with _kept_lock:
            hit = _kept.get(key)
        if hit and hit[0] > clock.monotonic():
            return opened(hit[1])
        try:
            entry, keep = ("ok", load()), seconds
        except Fallback as exc:
            entry, keep = ("failed", exc.reason, exc.detail), FAILED
        with _kept_lock:
            _kept.pop(key, None)
            _kept[key] = (clock.monotonic() + keep, entry)
            while len(_kept) > KEPT:
                gone, _ = _kept.popitem(last=False)
                _gates.pop(gone, None)
        return opened(entry)


def now(zone=NEW_YORK):
    return datetime.now(zone)


def fallback(reason):
    """The fields a Yahoo answer adds when Alpha Vantage was tried or skipped."""
    if reason is None:
        return {}
    return {"fallbackReason": reason.reason, "fallbackDetail": reason.detail}


def asset(symbol):
    """BTC-USD is the same asset as BTC."""
    base = symbol.removesuffix("-USD")
    return base if base in CRYPTO else symbol


def plain(symbol):
    """A plain US ticker (NVDA, XBI) or a crypto coin quoted in USD (BTC)."""
    if symbol in CRYPTO:
        return "crypto"
    if symbol.isascii() and symbol.isalpha() and symbol.isupper() and len(symbol) <= 5:
        return "stock"
    raise Fallback(
        "unsupported_symbol",
        f"{SOURCE} is used only for plain US tickers and USD crypto, not {symbol}.",
    )


def ask(function, **params):
    try:
        return alpha_vantage.call(function, timeout=TIMEOUT, **params)
    except Problem as exc:
        raise Fallback(getattr(exc, "reason", "unavailable"), exc.detail) from None


def number(raw):
    value = markets.number(raw)
    return value if value is not None and value > 0 else None


def field(row, name):
    """1. open, or 1a. open (USD) in older digital currency replies. A value marked
    with any other currency is never read as dollars."""
    for key, value in row.items():
        label, _, unit = key.split(". ", 1)[-1].partition(" (")
        if label == name and unit in ("", "USD)"):
            return value
    return None


def table(data, symbol, label, matches, key):
    """The dated rows of the series named `key`, after checking whose they are.
    Another series in the reply, such as intraday bars, is never read instead."""
    meta = data.get("Meta Data")
    series = data.get(key)
    if not isinstance(meta, dict) or not isinstance(series, dict) or not series:
        raise Fallback("no_data", f"{SOURCE} returned no {label} for {symbol}.")
    if not matches(meta):
        raise Fallback(
            "unsupported_symbol", f"{SOURCE} returned {label} for another market."
        )
    rows = []
    for day, row in series.items():
        try:
            when = date.fromisoformat(str(day)[:10])
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append((when, row))
    if not rows:
        raise Fallback("no_data", f"{SOURCE} returned no {label} for {symbol}.")
    return sorted(rows, key=lambda r: r[0])


def meta_value(meta, name):
    return str(field(meta, name) or "").strip().upper()


def daily(symbol):
    """Every daily bar Alpha Vantage gives this key, cached for an hour."""
    kind = plain(symbol)

    def load():
        if kind == "crypto":
            data = ask("DIGITAL_CURRENCY_DAILY", symbol=symbol, market="USD")
            rows = table(
                data,
                symbol,
                "daily bars",
                lambda m: (
                    meta_value(m, "Digital Currency Code") == symbol
                    and meta_value(m, "Market Code") == "USD"
                ),
                "Time Series (Digital Currency Daily)",
            )
            return {"function": "DIGITAL_CURRENCY_DAILY", "zone": "UTC", "rows": rows}
        data = ask("TIME_SERIES_DAILY", symbol=symbol, outputsize="compact")
        rows = table(
            data,
            symbol,
            "daily bars",
            lambda m: meta_value(m, "Symbol") == symbol,
            "Time Series (Daily)",
        )
        return {"function": "TIME_SERIES_DAILY", "zone": NEW_YORK.key, "rows": rows}

    return remembered(f"alpha:DAILY:{symbol}", KEEP["daily"], load)


def ohlc(row):
    values = [number(field(row, k)) for k in ("open", "high", "low", "close")]
    o, h, low, c = values
    if None in values or not low <= min(o, c) <= max(o, c) <= h:
        return None
    return o, h, low, c


def span(rows, days, kind, symbol, label):
    """The bar before the window, then every bar in the last `days` before today,
    as (day, open, high, low, close, row). Today never counts, as in Yahoo history.
    Each date appears once, every row is complete, no gap is wider than the venue
    allows and the last bar is recent; any flaw sends the whole read to Yahoo."""
    end = now(UTC if kind == "crypto" else NEW_YORK).date()
    start = end - timedelta(days=days)
    rows = [(d, r) for d, r in rows if d < end]
    dates = [d for d, _ in rows]
    if len(set(dates)) != len(dates):
        raise Fallback("no_data", f"{SOURCE} {symbol} {label} repeat a date.")
    if not rows or (end - rows[-1][0]).days > FRESH[kind]:
        last = rows[-1][0].isoformat() if rows else "none"
        raise Fallback("out_of_date", f"{SOURCE} {symbol} {label} end {last}.")
    before = sum(d < start for d in dates)
    # A bar before the window proves the rows reach back to its first day.
    if not before:
        raise Fallback(
            "incomplete", f"{SOURCE} {symbol} {label} start {dates[0]}, after {start}."
        )
    kept = rows[before - 1 :]
    for (a, _), (b, _) in zip(kept, kept[1:], strict=False):
        if (b - a).days > SPACING[kind]:
            raise Fallback("incomplete", f"{SOURCE} {symbol} {label} miss {a} to {b}.")
    out = []
    for day, row in kept:
        values = ohlc(row)
        if values is None:
            raise Fallback(
                "no_data", f"{SOURCE} {symbol} {label} are incomplete on {day}."
            )
        out.append((day, *values, row))
    return out


def bars(symbol, days):
    """Completed daily bars over the last `days` calendar days, all from Alpha
    Vantage, or Fallback when it cannot cover them exactly."""
    symbol = asset(symbol)
    kind = plain(symbol)
    found = daily(symbol)
    rows = span(found["rows"], days, kind, symbol, "daily bars")
    for prior, bar in zip(rows, rows[1:], strict=False):
        if kind == "stock" and not GAP[0] <= bar[1] / prior[4] <= GAP[1]:
            raise Fallback("split", f"{SOURCE} {symbol} bars jump on {bar[0]}.")
    return {
        "source": f"{SOURCE} · {found['function']}",
        "zone": found["zone"],
        "daily": kind == "crypto",
        "bars": [r[:5] for r in rows[1:]],
        "dropped": [],
    }


def weekly(symbol, days):
    """Weekly bars over the last `days` for a plain US ticker, raw prices only
    when no split falls inside them."""
    symbol = asset(symbol)
    if plain(symbol) != "stock":
        raise Fallback("no_access", f"{SOURCE} weekly bars here cover US stocks only.")

    def load():
        data = ask("TIME_SERIES_WEEKLY_ADJUSTED", symbol=symbol)
        return table(
            data,
            symbol,
            "weekly bars",
            lambda m: meta_value(m, "Symbol") == symbol,
            "Weekly Adjusted Time Series",
        )

    found = remembered(f"alpha:WEEKLY:{symbol}", KEEP["weekly"], load)
    rows = span(found, days, "weekly", symbol, "weekly bars")
    ratios = []
    for bar in rows:
        adjusted = number(field(bar[5], "adjusted close"))
        if adjusted is None:
            raise Fallback("no_data", f"{SOURCE} {symbol} lacks an adjusted close.")
        ratios.append(adjusted / bar[4])
    for (a, b), bar in zip(
        zip(ratios, ratios[1:], strict=False), rows[1:], strict=False
    ):
        if not RATIO[0] <= b / a <= RATIO[1]:
            raise Fallback("split", f"{SOURCE} {symbol} has a split near {bar[0]}.")
    return {"bars": [r[:5] for r in rows[1:]], "dropped": []}


def last_session(current):
    """The latest US weekday whose close is final. Holidays are not known here, so
    a holiday makes the quote look old and Yahoo answers instead."""
    day = current.date()
    if current.weekday() < 5 and current.time() >= CLOSED:
        return day
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def quote(symbol):
    """The latest close, only while the US market is shut and the close is the last
    session's: during trading hours a close is not the current price."""
    symbol = asset(symbol)
    if plain(symbol) != "stock":
        raise Fallback("unsupported_symbol", f"{SOURCE} quotes here are US stocks.")
    current = now()
    if current.weekday() < 5 and OPEN <= current.time() < CLOSED:
        raise Fallback(
            "out_of_date", f"{SOURCE} gives the last close only; the market is open."
        )

    def load():
        data = ask("GLOBAL_QUOTE", symbol=symbol)
        row = data.get("Global Quote")
        if not isinstance(row, dict) or not row:
            raise Fallback("no_data", f"{SOURCE} has no quote for {symbol}.")
        return row

    row = remembered(f"alpha:QUOTE:{symbol}", KEEP["quote"], load)
    if meta_value(row, "symbol") != symbol:
        raise Fallback("unsupported_symbol", f"{SOURCE} quoted another symbol.")
    price = number(field(row, "price"))
    try:
        day = date.fromisoformat(str(field(row, "latest trading day")))
    except ValueError:
        day = None
    if price is None or day is None:
        raise Fallback("no_data", f"{SOURCE} quote for {symbol} is incomplete.")
    if day != last_session(current):
        raise Fallback("out_of_date", f"{SOURCE} close for {symbol} is from {day}.")
    return {
        "price": str(price),
        "source": f"{SOURCE} · GLOBAL_QUOTE close {day}",
        "venue": VENUE,
        "priceType": "close",
        "asOf": datetime.combine(day, time(16), NEW_YORK).isoformat(),
    }


def search(query):
    """US tickers quoted in USD that Alpha Vantage matches to the text. Other
    listings use symbols Yahoo would not read, so they are left to Yahoo."""
    text = str(query).strip()

    def load():
        data = ask("SYMBOL_SEARCH", keywords=text)
        rows = data.get("bestMatches")
        return rows if isinstance(rows, list) else []

    rows = remembered(f"alpha:SEARCH:{text.casefold()}", KEEP["search"], load)
    matches = [
        {
            "symbol": str(field(r, "symbol")).strip(),
            "name": field(r, "name"),
            "type": field(r, "type"),
            "region": "United States",
            "currency": "USD",
        }
        for r in rows
        if isinstance(r, dict)
        and field(r, "region") == "United States"
        and field(r, "currency") == "USD"
        and field(r, "symbol")
    ][:8]
    if not matches:
        raise Fallback("no_data", f"{SOURCE} has no US ticker matching {text}.")
    return {
        "query": text,
        "source": f"{SOURCE} · SYMBOL_SEARCH",
        "venue": VENUE,
        "matches": matches,
    }
