"""Read-only price charts for the Overview watchlist, from Yahoo Finance's free chart.

Every value comes from the source as returned: rows without a close are dropped, never
filled, and nothing is sampled or invented. No account, order or model is involved.
"""

import re
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel

from . import markets
from .contracts import CRYPTO
from .errors import DataIssue, Invalid, NotFound, Unavailable

router = APIRouter()
SOURCE = "Yahoo Finance"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
TICKER = re.compile(r"^\^?[A-Z0-9][A-Z0-9.=\-]{0,14}$")
Range = Literal["1D", "7D", "30D", "90D", "5Y"]
# Yahoo bar size, look-back in days (None: the latest session) and cache seconds.
WINDOWS: dict[str, tuple[str, int | None, int]] = {
    "1D": ("5m", None, 60),
    "7D": ("30m", 7, 300),
    "30D": ("60m", 30, 300),
    "90D": ("1d", 90, 900),
    "5Y": ("1wk", 5 * 365, 3600),
}


class Point(BaseModel):
    t: datetime
    price: Decimal


class Chart(BaseModel):
    symbol: str
    name: str
    market: Literal["stocks", "crypto"]
    range: Range
    interval: str  # Bar size: 5m, 30m, 60m, 1d or 1wk.
    currency: Literal["USD"]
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
            timeout=10,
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


def bars(data):
    """(time, open, high, low, close) for complete, consistent bars in time order,
    and how many were left out."""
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
    kept = []
    for i, stamp in enumerate(stamps):
        t = moment(stamp)
        o, h, low, c = (number(column[i]) for column in columns)
        if (
            t
            and None not in (o, h, low, c)
            and low <= min(o, c) <= max(o, c) <= h
            and (not kept or t > kept[-1][0])
        ):
            kept.append((t, o, h, low, c))
    return kept, len(stamps) - len(kept)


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
        points=[Point(t=r[0], price=r[4]) for r in rows],
        dropped=dropped,
    )


def chart(symbol: str, period: str) -> Chart:
    symbol = symbol.strip().upper()
    if not TICKER.match(symbol):
        raise Invalid("Use a Yahoo Finance ticker such as NVDA, BTC or ^NDX")
    interval, days, seconds = WINDOWS[period]
    ticker = symbol + "-USD" if symbol in CRYPTO else symbol

    def load():
        window = {"interval": interval}
        if days is None:
            window["range"] = "1d"
        else:
            now = int(time.time())
            window |= {"period1": now - days * 86400, "period2": now}
        return parse(symbol, period, fetch(ticker, window))

    return markets.cached(f"chart:{ticker}:{period}", seconds, load)


@router.get("/market/chart")
def market_chart(
    symbol: Annotated[str, Query(min_length=1, max_length=16)],
    range: Range = "1D",
) -> Chart:
    """Bar closes for one ticker over a range, oldest first, from Yahoo Finance.

    1D is the latest session compared with the previous close; other ranges compare
    with their first close. Errors: 422 for an unsupported ticker or currency, 404
    when the source has no prices, 503 when it is unreachable, rate limited or its
    reply is unreadable."""
    return chart(symbol, range)
