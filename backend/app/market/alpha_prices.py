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
BELL = time(16)  # A regular session's last bar ends here.
KEEP = {"daily": 3600, "weekly": 21600, "search": 86400, "quote": 900}
FAILED = 60  # Seconds a failed read is answered from memory instead of asked again.
KEPT = 100  # Most replies and failures held at once; the oldest goes first.
LISTS = 300  # The same for searches and headline lists.
HISTORY = 2000  # Days of a full daily series kept: 5Y charts and 1095-day reads.
PLACES = Decimal("0.000001")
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


class Empty(Fallback):
    """Alpha Vantage answered in good form and has nothing for this read."""


# key: (monotonic expiry, ("ok", value) or ("failed", reason, detail)). A failure
# keeps only its code and text, never the exception.
_kept: OrderedDict[str, tuple[float, tuple]] = OrderedDict()
_gates: dict[str, Lock] = {}
# Searches and headline lists, one per query, apart so typing never evicts prices.
_lists: OrderedDict[str, tuple[float, tuple]] = OrderedDict()
_list_gates: dict[str, Lock] = {}
_kept_lock = Lock()


def enabled():
    return alpha_vantage.prices()


def reset():
    """Forget kept replies, failures, calls and pauses. Tests only."""
    with _kept_lock:
        _kept.clear()
        _lists.clear()
    alpha_vantage.reset()


def opened(entry):
    if entry[0] == "failed":
        raise Fallback(entry[1], entry[2])
    return entry[1]


def remembered(key, seconds, load, lists=False):
    """load() once however many callers miss together. A reply is kept `seconds`,
    a failure FAILED seconds, so a failing source is asked once, not per caller.
    `lists` keeps searches and headlines apart from prices."""
    kept, gates, size = (_lists, _list_gates, LISTS) if lists else (_kept, _gates, KEPT)
    with _kept_lock:
        hit = kept.get(key)
        if hit and hit[0] > clock.monotonic():
            return opened(hit[1])
        gate = gates.setdefault(key, Lock())
    with gate:
        with _kept_lock:
            hit = kept.get(key)
        if hit and hit[0] > clock.monotonic():
            return opened(hit[1])
        try:
            entry, keep = ("ok", load()), seconds
        except Fallback as exc:
            entry, keep = ("failed", exc.reason, exc.detail), FAILED
        with _kept_lock:
            kept.pop(key, None)
            kept[key] = (clock.monotonic() + keep, entry)
            while len(kept) > size:
                gone, _ = kept.popitem(last=False)
                gates.pop(gone, None)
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


def table(data, symbol, label, matches, key, stamped=False):
    """The dated rows of the series named `key`, after checking whose they are.
    Another series in the reply, such as intraday bars, is never read instead.
    With `stamped`, rows carry their time as sent, still without a zone."""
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
            when = (
                datetime.fromisoformat(str(day))
                if stamped
                else date.fromisoformat(str(day)[:10])
            )
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append((when, row))
    if not rows:
        raise Fallback("no_data", f"{SOURCE} returned no {label} for {symbol}.")
    return sorted(rows, key=lambda r: r[0])


def meta_value(meta, name):
    return str(field(meta, name) or "").strip().upper()


def premium():
    return alpha_vantage.premium()


def split_adjusted(rows):
    """Raw OHLC divided by every later split, as Yahoo shows it. Dividends are
    never applied, so adjusted close is not used. Only the last HISTORY days are
    kept."""
    # Only rows before today count: a row dated today or later, wrong or not,
    # never changes an earlier price or where HISTORY starts.
    today = now().date()
    rows = [r for r in rows if r[0] < today]
    if not rows:
        raise Fallback("out_of_date", f"{SOURCE} has no completed daily bar.")
    newest = rows[-1][0]
    rows = [r for r in rows if (newest - r[0]).days <= HISTORY]
    names = ("1. open", "2. high", "3. low", "4. close")
    out, factor = [], Decimal(1)
    try:
        for day, row in reversed(rows):
            split = number(field(row, "split coefficient"))
            if split is None:
                raise Fallback("no_data", f"{SOURCE} daily bars lack a split factor.")
            values = ohlc(row)
            adjusted = {}
            if values:
                adjusted = {
                    n: str((v / factor).quantize(PLACES))
                    for n, v in zip(names, values, strict=True)
                }
            out.append((day, adjusted))
            factor *= split
    except ArithmeticError:
        raise Fallback(
            "no_data", f"{SOURCE} daily bars hold unusable numbers."
        ) from None
    return out[::-1]


def daily(symbol):
    """Every daily bar Alpha Vantage gives this key, cached for an hour."""
    kind = plain(symbol)
    full = kind == "stock" and premium()

    def load():
        if full:
            data = ask("TIME_SERIES_DAILY_ADJUSTED", symbol=symbol, outputsize="full")
            rows = table(
                data,
                symbol,
                "daily bars",
                lambda m: meta_value(m, "Symbol") == symbol,
                "Time Series (Daily)",
            )
            return {
                "function": "TIME_SERIES_DAILY_ADJUSTED",
                "label": "split-adjusted completed daily bars",
                "zone": NEW_YORK.key,
                "rows": split_adjusted(rows),
            }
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

    key = f"alpha:DAILY{':FULL' if full else ''}:{symbol}"
    return remembered(key, KEEP["daily"], load)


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
    label = found.get("label", "completed daily bars")
    return {
        "source": f"{SOURCE} · {found['function']} · {label}",
        "zone": found["zone"],
        "daily": kind == "crypto",
        "bars": [r[:5] for r in rows[1:]],
        "dropped": [],
    }


def weeks(bars):
    """Monday-to-Friday bars from daily ones: first open, highest high, lowest low,
    last close, dated by the week's first session."""
    out = []
    for bar in bars:
        if out and bar[0].isocalendar()[:2] == out[-1][0].isocalendar()[:2]:
            day, o, h, low, _ = out[-1]
            out[-1] = (day, o, max(h, bar[2]), min(low, bar[3]), bar[4])
        else:
            out.append(bar)
    return out


def weekly(symbol, days):
    """Weekly bars over the last `days` for a plain US ticker. With Premium they
    are built from split-adjusted daily bars; otherwise raw weekly prices, only
    when no split falls inside them."""
    symbol = asset(symbol)
    if plain(symbol) != "stock":
        raise Fallback("no_access", f"{SOURCE} weekly bars here cover US stocks only.")
    if premium():
        daily_bars = bars(symbol, days)["bars"]
        # A week is dated by its first session; its close is from the last.
        return {"bars": weeks(daily_bars), "last": daily_bars[-1][0], "dropped": []}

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


# Chart range: bar size, look-back days and seconds a reply is kept.
# A 5-minute bar changes every 5 minutes: asking more often only spends calls.
INTRADAY = {"1D": ("5min", 1, 300), "7D": ("30min", 7, 300), "30D": ("60min", 30, 300)}
DELAY = timedelta(minutes=40)  # 15 minutes' delay, a bar's length and some slack.
LATE = timedelta(minutes=15)  # Premium stock bars and quotes are this far behind.


def opens(t, step, zone):
    """The bar starting at t holds its day's 09:30 open."""
    return t <= datetime.combine(t.date(), OPEN, zone) < t + step


def inside(t, step, zone):
    """The bar starting at t lies within regular hours, never before or after."""
    day = t.date()
    return datetime.combine(day, OPEN, zone) < t + step and t < datetime.combine(
        day, BELL, zone
    )


def weekday_after(day):
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def rings(t, step, zone):
    """The bar starting at t holds its day's regular 16:00 close, however bars of
    this size are aligned."""
    return t < datetime.combine(t.date(), BELL, zone) <= t + step


def session_open(current):
    return current.weekday() < 5 and OPEN <= current.time() < CLOSED


def intraday(symbol, period):
    """Intraday bars for a chart range with Premium: 15-minute delayed bars for a
    US stock (1D, 7D, 30D when they cover it), 5-minute bars for crypto (1D only).
    Times are used exactly as sent. 1D also gives the previous session's last
    close, never one from the same day."""
    symbol = asset(symbol)
    kind = plain(symbol)
    if not premium() or period not in INTRADAY or (kind == "crypto" and period != "1D"):
        raise Fallback("no_access", f"{SOURCE} has no {period} intraday bars here.")
    interval, days, seconds = INTRADAY[period]
    step = timedelta(minutes=int(interval.removesuffix("min")))

    def described(data, zones):
        """Only bars of this size in the zone they are read in; a Premium stock
        reply must say its bars are delayed."""
        meta = data.get("Meta Data")
        if not isinstance(meta, dict):
            return
        marked = "DATA DELAYED BY 15 MINUTES" in meta_value(meta, "Information")
        if kind == "stock" and not marked:
            raise Fallback("no_access", f"{SOURCE} did not mark {symbol} as delayed.")
        if (
            meta_value(meta, "Interval") != interval.upper()
            or meta_value(meta, "Time Zone") not in zones
        ):
            raise Fallback(
                "no_data", f"{SOURCE} {symbol} bars are not {interval} in {zones[0]}."
            )

    def load():
        if kind == "crypto":
            data = ask(
                "CRYPTO_INTRADAY",
                symbol=symbol,
                market="USD",
                interval=interval,
                outputsize="full",
            )
            described(data, ("UTC",))
            rows = table(
                data,
                symbol,
                "intraday bars",
                lambda m: (
                    meta_value(m, "Digital Currency Code") == symbol
                    and meta_value(m, "Market Code") == "USD"
                ),
                f"Time Series Crypto ({interval})",
                stamped=True,
            )
            return {"zone": "UTC", "rows": rows}
        data = ask(
            "TIME_SERIES_INTRADAY",
            symbol=symbol,
            interval=interval,
            entitlement="delayed",
            extended_hours="false",
            adjusted="false",
            outputsize="full",
        )
        described(data, ("US/EASTERN", "AMERICA/NEW_YORK"))
        rows = table(
            data,
            symbol,
            "intraday bars",
            lambda m: meta_value(m, "Symbol") == symbol,
            f"Time Series ({interval})",
            stamped=True,
        )
        return {"zone": NEW_YORK.key, "rows": rows}

    shut = kind == "stock" and not session_open(now())
    found = remembered(f"alpha:INTRADAY:{symbol}:{interval}:{shut}", seconds, load)
    zone = ZoneInfo(found["zone"])
    current = now(zone)
    rows = [(t.replace(tzinfo=zone), r) for t, r in found["rows"]]
    # Nothing from the future: a delayed stock bar starts 15 minutes back or more.
    latest = current - (LATE if kind == "stock" else timedelta())
    rows = [(t, r) for t, r in rows if t <= latest]
    times = [t for t, _ in rows]
    if not rows or len(set(times)) != len(times):
        raise Fallback("no_data", f"{SOURCE} {symbol} intraday bars are unusable.")
    if kind == "crypto":
        expected = current.date()
        fresh = current - times[-1] <= DELAY
    elif session_open(current):
        expected = current.date()
        fresh = current - times[-1] <= DELAY
    else:
        # A shut market needs the session's regular last bar; an early close or a
        # holiday that cannot be confirmed leaves the chart to Yahoo.
        expected = last_session(current)
        fresh = rings(times[-1], step, zone)
    if times[-1].date() != expected or not fresh:
        raise Fallback(
            "out_of_date", f"{SOURCE} {symbol} intraday bars end {times[-1]}."
        )
    if period == "1D":
        start = datetime.combine(expected, time(), zone)
        prior = [(t, r) for t, r in rows if t < start]
        kept = [(t, r) for t, r in rows if t >= start]
    else:
        start = current - timedelta(days=days)
        prior = [(t, r) for t, r in rows if t < start]
        if not prior:
            raise Fallback(
                "incomplete", f"{SOURCE} {symbol} {interval} bars start after {start}."
            )
        kept = prior[-1:] + [(t, r) for t, r in rows if t >= start]
    if not kept:
        raise Fallback("no_data", f"{SOURCE} has no {symbol} bars in {period}.")
    out = []
    for t, r in kept:
        values = ohlc(r)
        if values is None:
            raise Fallback("no_data", f"{SOURCE} {symbol} bar at {t} is incomplete.")
        if kind == "stock" and not inside(t, step, zone):
            raise Fallback("incomplete", f"{SOURCE} {symbol} bar at {t} is off hours.")
        if out:
            last = out[-1]
            # Crypto never pauses. A US session has every bar from its open to
            # its close, and the next session is the next weekday.
            if kind == "crypto" or t.date() == last[0].date():
                if t - last[0] != step:
                    raise Fallback(
                        "incomplete", f"{SOURCE} {symbol} bars skip {last[0]}."
                    )
            elif not (
                rings(last[0], step, zone)
                and opens(t, step, zone)
                and t.date() == weekday_after(last[0].date())
            ):
                raise Fallback(
                    "incomplete", f"{SOURCE} {symbol} bars miss a session near {t}."
                )
            if kind == "stock" and not GAP[0] <= values[0] / last[4] <= GAP[1]:
                raise Fallback("split", f"{SOURCE} {symbol} bars jump at {t}.")
        out.append((t, *values))
    # 1D shows the whole day from its first bar: the open, or crypto's midnight.
    first = out[0][0]
    if period == "1D" and not (
        first == start if kind == "crypto" else opens(first, step, zone)
    ):
        raise Fallback("incomplete", f"{SOURCE} {symbol} bars start at {first}.")
    if period != "1D":
        out = out[1:]
    previous = None
    if period == "1D" and prior:
        t, r = prior[-1]
        values = ohlc(r)
        # The previous session's regular last bar (crypto 23:55), else left empty.
        last = (
            t + step == start
            if kind == "crypto"
            else rings(t, step, zone) and expected == weekday_after(t.date())
        )
        if values and last:
            previous = values[3]
            # A jump overnight looks like a split: no fake fall or rise is shown.
            if kind == "stock" and not GAP[0] <= out[0][1] / previous <= GAP[1]:
                raise Fallback("split", f"{SOURCE} {symbol} bars jump at {first}.")
    if not out:
        raise Fallback("no_data", f"{SOURCE} has no {symbol} bars in {period}.")
    return {
        "bars": out,
        "previousClose": previous,
        "priceType": "delayed" if kind == "stock" else "latest",
    }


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
    """The latest close while the US market is shut and the close is the last
    session's. With Premium, while it is open, the 15-minute delayed price of
    today. Both are dated by their trading day only: no time is given, so none is
    made up, not even a close on a short session."""
    symbol = asset(symbol)
    if plain(symbol) != "stock":
        raise Fallback("unsupported_symbol", f"{SOURCE} quotes here are US stocks.")
    current = now()
    trading = session_open(current)
    delayed = premium()
    if trading and not delayed:
        raise Fallback(
            "out_of_date", f"{SOURCE} gives the last close only; the market is open."
        )

    def load():
        params = {"entitlement": "delayed"} if delayed else {}
        data = ask("GLOBAL_QUOTE", symbol=symbol, **params)
        # While trading, only a reply marked 15 minutes delayed is called so.
        row = None if trading else data.get("Global Quote")
        if delayed and not row:
            row = data.get("Global Quote - DATA DELAYED BY 15 MINUTES")
        if not isinstance(row, dict) or not row:
            raise Fallback("no_data", f"{SOURCE} has no quote for {symbol}.")
        return row

    # A price read while trading is never kept as the close, nor the reverse.
    key = f"alpha:QUOTE{':DELAYED' if delayed else ''}:{trading}:{symbol}"
    row = remembered(key, 60 if trading else KEEP["quote"], load)
    if meta_value(row, "symbol") != symbol:
        raise Fallback("unsupported_symbol", f"{SOURCE} quoted another symbol.")
    price = number(field(row, "price"))
    try:
        day = date.fromisoformat(str(field(row, "latest trading day")))
    except ValueError:
        day = None
    if price is None or day is None:
        raise Fallback("no_data", f"{SOURCE} quote for {symbol} is incomplete.")
    if day != (current.date() if trading else last_session(current)):
        raise Fallback("out_of_date", f"{SOURCE} price for {symbol} is from {day}.")
    found = {
        "price": str(price),
        "venue": VENUE,
        "tradingDay": day.isoformat(),
    }
    if trading:
        return found | {
            "source": f"{SOURCE} · GLOBAL_QUOTE delayed 15 min {day}",
            "priceType": "delayed",
        }
    return found | {
        "source": f"{SOURCE} · GLOBAL_QUOTE close {day}",
        "priceType": "close",
    }


def search(query):
    """US tickers quoted in USD that Alpha Vantage matches to the text. Other
    listings use symbols Yahoo would not read, so they are left to Yahoo."""
    text = str(query).strip()

    def load():
        data = ask("SYMBOL_SEARCH", keywords=text)
        rows = data.get("bestMatches")
        if not isinstance(rows, list):  # Not an empty answer: an unreadable one.
            raise Fallback("no_data", f"{SOURCE} returned an unreadable search.")
        return rows

    key = f"alpha:SEARCH:{text.casefold()}"
    rows = remembered(key, KEEP["search"], load, lists=True)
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
        raise Empty("no_data", f"{SOURCE} has no US ticker matching {text}.")
    # A name echoing the key never reaches a client or the model.
    return alpha_vantage.scrubbed(
        {
            "query": text,
            "source": f"{SOURCE} · SYMBOL_SEARCH",
            "venue": VENUE,
            "matches": matches,
        },
        alpha_vantage.api_key(),
    )
