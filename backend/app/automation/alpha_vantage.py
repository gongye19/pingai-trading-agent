"""Optional Alpha Vantage research for US stocks: company overview, quarterly
earnings and per-ticker news sentiment, for the agent's read tools only.

The key comes from ALPHA_VANTAGE_API_KEY, in the process environment or this
backend's .env, read at call time. Public and Railway hosts never use it. It is
sent only in the request query, never logged, returned, or put in an error.
Calls are capped per process at ALPHA_VANTAGE_PER_MINUTE and ALPHA_VANTAGE_PER_DAY,
by default the free tier's 5 a minute and 25 a day, with at most
ALPHA_VANTAGE_CONCURRENT (2) in flight so a burst of charts is not refused upstream.
A per-second or per-minute limit reply pauses calls for a few seconds or a minute;
a daily limit, key or plan reply pauses all calls for an hour; a premium-endpoint
reply pauses only that function. A reply carrying a message field is demo data
and is never used. Results are cached and carry their function, the source's own
dates and when they were fetched. Every refusal carries a reason code for the
caller's fallback.
"""

import logging
import os
import re
import time
from collections import deque
from datetime import UTC, datetime
from threading import Condition, Lock
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from app import public_access
from app.contracts import CRYPTO
from app.database import ROOT
from app.errors import DataIssue, NotFound, Problem, Unavailable
from app.market import markets

SOURCE = "Alpha Vantage"
URL = "https://www.alphavantage.co/query"
TIMEOUT = httpx.Timeout(6.0, connect=3.0)
PER_MINUTE = 5
PER_DAY = 25
PAUSE = 3600  # After a daily limit, key or plan reply, no calls for this long.
BACKOFF = {"second": 5, "minute": 60}  # After a short limit, calls resume after this.
CONCURRENT = 2
WAIT = 3  # Seconds a call waits for room among those in flight.
# Cache seconds per function.
KEEP = {"OVERVIEW": 86400, "EARNINGS": 43200, "NEWS_SENTIMENT": 1800}
ONLY = f"{SOURCE} is set to earnings only."
TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
COIN = re.compile(r"^CRYPTO:[A-Z0-9]{2,10}$")  # How NEWS_SENTIMENT names a coin.
MOST = 20  # Articles kept per ticker.
EMPTY = {"", "None", "none", "-", "N/A"}
PROFILE = {
    "Name": "name",
    "Exchange": "exchange",
    "Currency": "currency",
    "Country": "country",
    "Sector": "sector",
    "Industry": "industry",
    "FiscalYearEnd": "fiscalYearEnd",
    "LatestQuarter": "latestQuarter",
}
METRICS = {
    "MarketCapitalization": "marketCapitalization",
    "RevenueTTM": "revenueTTM",
    "PERatio": "peRatio",
    "ForwardPE": "forwardPE",
    "PEGRatio": "pegRatio",
    "PriceToSalesRatioTTM": "priceToSalesTTM",
    "PriceToBookRatio": "priceToBook",
    "EPS": "epsTTM",
    "ProfitMargin": "profitMargin",
    "OperatingMarginTTM": "operatingMarginTTM",
    "ReturnOnEquityTTM": "returnOnEquityTTM",
    "QuarterlyRevenueGrowthYOY": "quarterlyRevenueGrowthYOY",
    "QuarterlyEarningsGrowthYOY": "quarterlyEarningsGrowthYOY",
    "DividendYield": "dividendYield",
    "Beta": "beta",
    "52WeekHigh": "52WeekHigh",
    "52WeekLow": "52WeekLow",
    "AnalystTargetPrice": "analystTargetPrice",
    "AnalystRatingStrongBuy": "analystStrongBuy",
    "AnalystRatingBuy": "analystBuy",
    "AnalystRatingHold": "analystHold",
    "AnalystRatingSell": "analystSell",
    "AnalystRatingStrongSell": "analystStrongSell",
}
EARNINGS = (
    "fiscalDateEnding",
    "reportedDate",
    "reportedEPS",
    "estimatedEPS",
    "surprisePercentage",
)
_calls: deque[float] = deque()
_day: list = [None, 0]  # UTC date, calls made that day.
_paused = [0.0, "limit"]  # Monotonic time calls may resume, and why they stopped.
_premium: dict[str, float] = {}  # Function: monotonic time it may be asked again.
_lock = Lock()
_room = Condition(_lock)
_flying = [0]


class Redact(logging.Filter):
    """httpx logs each request URL at INFO; never let the key reach a log."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(redacted(a) for a in record.args)
        record.msg = redacted(record.msg)
        return True


HIDDEN = re.compile(r"(apikey=)[^&\s\"'<>]*", re.IGNORECASE)


def redacted(value):
    if isinstance(value, httpx.URL | str) and "apikey=" in str(value).lower():
        return HIDDEN.sub(r"\1[hidden]", str(value))
    return value


def scrubbed(data, secret=None):
    """Data with every apikey= value, and the key itself when given, hidden. Any
    source might echo a request URL; none of it may reach the model or a client."""
    if isinstance(data, str):
        text = redacted(data)
        return text.replace(secret, "[hidden]") if secret and len(secret) > 7 else text
    if isinstance(data, dict):
        return {k: scrubbed(v, secret) for k, v in data.items()}
    if isinstance(data, list):
        return [scrubbed(v, secret) for v in data]
    if isinstance(data, tuple):
        return tuple(scrubbed(v, secret) for v in data)
    return data


logging.getLogger("httpx").addFilter(Redact())


def local_env():
    return dotenv_values(ROOT / ".env", interpolate=False)


def setting(name):
    """Hosted workspaces require opt-in and never consult a local file."""
    if public_access.enabled():
        if not public_access.hosted_source("ALPHA_VANTAGE"):
            return None
        return (os.getenv(name) or "").strip() or None
    value = os.getenv(name)
    if value is None:
        value = local_env().get(name)
    return (value or "").strip() or None


def api_key():
    return setting("ALPHA_VANTAGE_API_KEY")


def configured():
    return api_key() is not None


def earnings_only():
    """ALPHA_VANTAGE_EARNINGS_ONLY=1: ask only EARNINGS, which the free tier serves."""
    return setting("ALPHA_VANTAGE_EARNINGS_ONLY") == "1"


def prices():
    """ALPHA_VANTAGE_PRICES=1 with a key: research prices try Alpha Vantage first."""
    return configured() and setting("ALPHA_VANTAGE_PRICES") == "1"


def premium():
    """ALPHA_VANTAGE_PREMIUM=1 on top of prices: full split-adjusted daily bars,
    15-minute delayed intraday bars and quotes, and news first by default."""
    return prices() and setting("ALPHA_VANTAGE_PREMIUM") == "1"


def limit(name, default):
    raw = setting(name)
    return int(raw) if raw and raw.isdecimal() and int(raw) > 0 else default


def limits():
    """Calls allowed a minute and a day, from local settings or the free tier's."""
    return (
        limit("ALPHA_VANTAGE_PER_MINUTE", PER_MINUTE),
        limit("ALPHA_VANTAGE_PER_DAY", PER_DAY),
    )


def refusal(kind, detail, reason):
    """A Problem with the fallback reason code a price caller reports."""
    exc = kind(detail)
    exc.reason = reason
    return exc


def reset():
    """Forget calls, pauses and plan refusals. Tests only."""
    with _lock:
        _calls.clear()
        _day[:] = [None, 0]
        _paused[:] = [0.0, "limit"]
        _premium.clear()
        _flying[0] = 0


def mode():
    """None without a key, "earnings" for earnings only, else "full"."""
    if not configured():
        return None
    return "earnings" if earnings_only() else "full"


def spend(function=None):
    """Count one call against the per-minute and per-day caps, or refuse it, also
    when calls or this function were paused meanwhile."""
    now, today = time.monotonic(), datetime.now(UTC).date()
    per_minute, per_day = limits()
    with _lock:
        if now < _premium.get(function, 0):
            raise refusal(
                Unavailable, f"{SOURCE} {function} needs a premium plan.", "no_access"
            )
        if now < _paused[0]:
            raise refusal(
                Unavailable,
                f"{SOURCE} is paused after a rate-limit, key or plan reply.",
                _paused[1],
            )
        while _calls and _calls[0] <= now - 60:
            _calls.popleft()
        if _day[0] != today:
            _day[:] = [today, 0]
        if _day[1] >= per_day:
            raise refusal(
                Unavailable,
                f"{SOURCE} daily limit of {per_day} calls reached.",
                "limit",
            )
        if len(_calls) >= per_minute:
            raise refusal(
                Unavailable,
                f"{SOURCE} limit of {per_minute} calls a minute reached.",
                "limit",
            )
        _calls.append(now)
        _day[1] += 1


def pause(seconds=PAUSE, reason="limit"):
    """No calls for `seconds`; a longer pause already running is kept."""
    with _lock:
        until = time.monotonic() + seconds
        if until > _paused[0]:
            _paused[:] = [until, reason]


def board():
    """Wait briefly for room among the calls in flight, or refuse this one."""
    most = limit("ALPHA_VANTAGE_CONCURRENT", CONCURRENT)
    with _room:
        if not _room.wait_for(lambda: _flying[0] < most, timeout=WAIT):
            raise refusal(
                Unavailable, f"{SOURCE} is busy with other requests.", "limit"
            )
        _flying[0] += 1


def land():
    with _room:
        _flying[0] -= 1
        _room.notify()


def limited(notice):
    """How long a limit reply pauses calls: an hour for a daily limit."""
    if "per day" in notice or "daily" in notice:
        return PAUSE
    return BACKOFF["second" if "per second" in notice else "minute"]


def call(function, timeout=TIMEOUT, **params):
    """One Alpha Vantage reply as a dict. Errors never carry the key or the URL."""
    key = api_key()
    if not key:
        raise refusal(Unavailable, f"{SOURCE} is not configured.", "no_access")
    with _lock:
        locked = time.monotonic() < _premium.get(function, 0)
    if locked:
        raise refusal(
            Unavailable, f"{SOURCE} {function} needs a premium plan.", "no_access"
        )
    board()
    try:
        # Counted, and checked against a pause, only once it may go out. The slot
        # is freed only after the reply is read, so a limit reply pauses those
        # waiting before any of them is sent.
        spend(function)
        try:
            response = httpx.get(
                URL,
                params={"function": function, **params, "apikey": key},
                timeout=timeout,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise refusal(
                Unavailable, f"{SOURCE} unreachable.", "unavailable"
            ) from None
        return answer(function, response)
    finally:
        land()


def answer(function, response):
    """The reply's data, or the refusal it stands for; limits pause later calls."""
    if response.status_code == 429:
        pause(BACKOFF["minute"])
        raise refusal(Unavailable, f"{SOURCE} rate limit reached.", "limit")
    if response.is_error:
        raise refusal(
            Unavailable,
            f"{SOURCE} returned HTTP {response.status_code}.",
            "unavailable",
        )
    try:
        data = response.json()
    except ValueError:
        raise refusal(
            DataIssue, f"{SOURCE} returned an unreadable reply.", "no_data"
        ) from None
    if not isinstance(data, dict):
        raise refusal(DataIssue, f"{SOURCE} returned an unreadable reply.", "no_data")
    notice = " ".join(
        str(data[k]) for k in ("Note", "Information", "Error Message") if k in data
    ).casefold()
    # The free tier's limit reply also mentions premium plans: test it first.
    limit = ("rate limit", "per second", "per minute", "per day", "frequency")
    if any(w in notice for w in limit):
        pause(limited(notice))
        raise refusal(Unavailable, f"{SOURCE} rate limit reached.", "limit")
    if "apikey" in notice or "api key" in notice:
        pause(reason="no_access")
        raise refusal(Unavailable, f"{SOURCE} refused the configured key.", "no_access")
    # Only this function needs a plan: the others stay available.
    if "premium endpoint" in notice:
        with _lock:
            _premium[function] = time.monotonic() + PAUSE
        raise refusal(
            Unavailable, f"{SOURCE} {function} needs a premium plan.", "no_access"
        )
    if "premium" in notice or "subscription" in notice:
        pause(reason="no_access")
        raise refusal(
            Unavailable, f"{SOURCE} refused the configured key or plan.", "no_access"
        )
    if "Error Message" in data:
        raise refusal(
            NotFound,
            f"{SOURCE} has no {function} data for this request.",
            "unsupported_symbol",
        )
    # Some endpoints answer HTTP 200 with made-up sample rows and a message.
    if "message" in data:
        raise refusal(
            DataIssue, f"{SOURCE} {function} sent demo data, not used.", "no_data"
        )
    return data


def value(raw):
    return None if raw is None or str(raw).strip() in EMPTY else str(raw).strip()


def picked(row, names):
    out = {}
    for source, name in names.items():
        if (v := value(row.get(source))) is not None:
            out[name] = v
    return out


def symbol_of(ticker):
    """The ticker to ask for, only while this host still has a key: cached answers
    are never served once the key is gone or the host turned public."""
    if not configured():
        raise Unavailable(f"{SOURCE} is not configured.")
    symbol = str(ticker).strip().upper()
    if not TICKER.match(symbol):
        raise NotFound(f"{SOURCE} needs one US stock ticker such as NVDA.")
    return symbol


def same(symbol, returned, what):
    """Refuse a reply about another company."""
    if str(returned or "").strip().upper() != symbol:
        raise DataIssue(f"{SOURCE} returned {what} for another symbol, not {symbol}.")


def stamp():
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def overview(symbol):
    def load():
        data = call("OVERVIEW", symbol=symbol)
        if value(data.get("Symbol")) is None:
            raise NotFound(f"{SOURCE} has no company overview for {symbol}.")
        same(symbol, data.get("Symbol"), "a company overview")
        profile, metrics = picked(data, PROFILE), picked(data, METRICS)
        if not (profile or metrics):  # A shell with only the symbol is no answer.
            raise NotFound(f"{SOURCE} has no company overview for {symbol}.")
        return {"profile": profile, "metrics": metrics, "fetchedAt": stamp()}

    return markets.cached(f"alpha:OVERVIEW:{symbol}", KEEP["OVERVIEW"], load)


def earnings(symbol):
    def load():
        data = call("EARNINGS", symbol=symbol)
        rows = data.get("quarterlyEarnings")
        if rows:
            same(symbol, data.get("symbol"), "earnings")
        if not isinstance(rows, list) or not rows:
            raise NotFound(f"{SOURCE} has no quarterly earnings for {symbol}.")
        quarters = [
            {k: v for k in EARNINGS if (v := value(r.get(k))) is not None}
            for r in rows
            if isinstance(r, dict)
        ]
        # A quarter without its reported EPS carries no earnings.
        quarters = [q for q in quarters if "reportedEPS" in q][:4]
        if not quarters:
            raise NotFound(f"{SOURCE} has no quarterly earnings for {symbol}.")
        return {"quarters": quarters, "fetchedAt": stamp()}

    return markets.cached(f"alpha:EARNINGS:{symbol}", KEEP["EARNINGS"], load)


def fundamentals(ticker):
    """Company overview and the last four quarters' EPS against estimates. Either part
    alone is returned with the other listed as missing; both failing raises."""
    symbol = symbol_of(ticker)
    parts, missing = {}, []
    asked = (("OVERVIEW", overview), ("EARNINGS", earnings))
    if earnings_only():
        asked = asked[1:]
        missing.append(
            f"OVERVIEW: {ONLY} No company profile, valuation or analyst data."
        )
    for name, read in asked:
        try:
            parts[name] = read(symbol)
        except Problem as exc:
            missing.append(f"{name}: {exc.detail}")
            last = exc
    if not parts:
        raise type(last)("; ".join(missing))
    result = {
        "source": f"{SOURCE} · " + ", ".join(parts),
        "symbol": symbol,
        "fetchedAt": {k: v["fetchedAt"] for k, v in parts.items()},
        "units": "Money in the listed currency; margins, growth and yield as "
        "fractions (0.25 is 25%); surprisePercentage in percent.",
    }
    if "OVERVIEW" in parts:
        result |= {k: parts["OVERVIEW"][k] for k in ("profile", "metrics")}
    if "EARNINGS" in parts:
        result["quarterlyEarnings"] = parts["EARNINGS"]["quarters"]
    if missing:
        result["missing"] = missing
    return scrubbed(result, api_key())


def published(raw):
    """Alpha Vantage sends time_published as 20241227T153000, without a time zone."""
    try:
        return datetime.strptime(str(raw), "%Y%m%dT%H%M%S").isoformat()
    except ValueError:
        return None


def link(raw):
    """A web address with a valid host and port, else None."""
    url = value(raw)
    try:
        parts = urlsplit(url or "")
        parts.port  # noqa: B018 - raises on a malformed port.
    except ValueError:
        return None
    return url if parts.scheme in ("http", "https") and parts.hostname else None


def news(ticker, limit=10):
    """Recent articles about one ticker (NVDA) or coin (CRYPTO:BTC) with that
    ticker's relevance and sentiment, at most MOST."""
    text = str(ticker).strip().upper()
    # BTC or BTC-USD is the coin, never a fund listed under the same ticker.
    if text.removesuffix("-USD") in CRYPTO:
        text = "CRYPTO:" + text.removesuffix("-USD")
    coin = COIN.match(text)
    if coin and not configured():
        raise Unavailable(f"{SOURCE} is not configured.")
    symbol = coin[0] if coin else symbol_of(ticker)
    if earnings_only():  # Cached articles from a full setup are not served either.
        raise Unavailable(f"{ONLY} No news or sentiment.")

    def load():
        data = call("NEWS_SENTIMENT", tickers=symbol, sort="LATEST", limit=50)
        feed = data.get("feed")
        # No article matched: the feed is empty or absent with items "0". Any other
        # shape is unreadable, not an answer of nothing.
        if feed is None and str(data.get("items")) == "0":
            feed = []
        if not isinstance(feed, list):
            raise refusal(DataIssue, f"{SOURCE} returned no article list.", "no_data")
        # Read as UTC, a time after now is in the future. A US time zone is behind
        # UTC, so no genuine article is lost; the shown time stays as sent.
        latest = datetime.now(UTC).replace(tzinfo=None).isoformat()
        items = []
        for row in feed:
            if not isinstance(row, dict):
                continue
            tags = row.get("ticker_sentiment")
            mine = next(
                (
                    t
                    for t in (tags if isinstance(tags, list) else [])
                    if isinstance(t, dict) and t.get("ticker") == symbol
                ),
                None,
            )
            title, url = value(row.get("title")), link(row.get("url"))
            when = published(row.get("time_published"))
            if not (mine and title and url and when) or when > latest:
                continue
            items.append(
                {
                    "title": title[:200],
                    "url": url,
                    "publisher": value(row.get("source")),
                    "published": when,
                    "summary": (value(row.get("summary")) or "")[:300],
                    "relevance": value(mine.get("relevance_score")),
                    "sentiment": value(mine.get("ticker_sentiment_score")),
                    "sentimentLabel": value(mine.get("ticker_sentiment_label")),
                }
            )
            if len(items) >= MOST:
                break
        return {
            "source": f"{SOURCE} · NEWS_SENTIMENT",
            "symbol": symbol,
            "fetchedAt": stamp(),
            "results": items,
            "notes": "published has no time zone from the source. sentiment runs "
            "from -1 (bearish) to 1 (bullish); relevance from 0 to 1, for this "
            "ticker only.",
        }

    found = markets.cached(f"alpha:NEWS:{symbol}", KEEP["NEWS_SENTIMENT"], load)
    # An empty answer stays cached, so asking again spends no call.
    if not found["results"]:
        raise NotFound(f"{SOURCE} has no recent article about {symbol} with a link.")
    return scrubbed(found | {"results": found["results"][:limit]}, api_key())
