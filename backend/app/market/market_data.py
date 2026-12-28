"""Completed daily bars for backtests and tracking, from Yahoo or Hyperliquid Testnet.

Flawed rows are reported with their dates. The caller, usually the agent through a
plan, chooses what happens: fail, skip those rows, or use another source. The choice
is stored with the plan so every replay of it reads the data the same way.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from app.contracts import CRYPTO
from app.errors import NotBuilt, Unavailable
from app.market import hyperliquid as venue

YEARS_OF_DAYS = 1300


class MissingData(ValueError):
    pass


@dataclass(frozen=True)
class Bar:
    day: date
    opening: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class Series:
    symbol: str
    source: str
    zone: str
    daily: bool  # Trades every calendar day, like crypto.
    bars: list[Bar]
    skipped: list[str]


def bar(day, raw):
    if None in raw:
        return None
    try:
        o, h, low, c = (Decimal(str(x)) for x in raw)
    except ArithmeticError:
        return None
    if not all(v.is_finite() for v in (o, h, low, c)):
        return None
    if not 0 < low <= min(o, c) <= max(o, c) <= h:
        return None
    return Bar(day, o, h, low, c)


def yahoo(symbol):
    ticker = symbol + "-USD" if symbol in CRYPTO else symbol
    try:
        response = httpx.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/" + ticker,
            params={"range": "5y", "interval": "1d"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=12,
        )
        response.raise_for_status()
        data = response.json()["chart"]["result"][0]
        meta = data["meta"]
        if meta["symbol"].upper() != ticker.upper():
            raise MissingData(f"Yahoo Finance has no series for {ticker}")
        currency = meta.get("currency")
        if currency != "USD":
            raise NotBuilt(f"{ticker} is quoted in {currency}; only USD is supported")
        daily = meta.get("instrumentType") == "CRYPTOCURRENCY"
        zone = "UTC" if daily else meta.get("exchangeTimezoneName", "America/New_York")
        values = data["indicators"]["quote"][0]
        rows = [
            (
                datetime.fromtimestamp(ts, ZoneInfo(zone)).date(),
                [values[k][i] for k in ("open", "high", "low", "close")],
            )
            for i, ts in enumerate(data["timestamp"])
        ]
    except (httpx.HTTPError, LookupError, TypeError, ValueError) as exc:
        if isinstance(exc, MissingData):
            raise
        raise MissingData(f"Yahoo Finance unavailable for {ticker}") from exc
    return rows, zone, daily, "Yahoo Finance"


def hyperliquid(symbol):
    end = int(time.time() * 1000)
    try:
        data = venue.info(
            "candleSnapshot",
            req=dict(
                coin=symbol,
                interval="1d",
                startTime=end - YEARS_OF_DAYS * 86_400_000,
                endTime=end,
            ),
        )
    except httpx.HTTPError as exc:
        raise MissingData("Hyperliquid Testnet candles unavailable") from exc
    if not data:
        raise MissingData(f"Hyperliquid Testnet has no daily candles for {symbol}")
    rows = [
        (
            datetime.fromtimestamp(c["t"] / 1000, ZoneInfo("UTC")).date(),
            [c["o"], c["h"], c["l"], c["c"]],
        )
        for c in sorted(data, key=lambda c: c["t"])
    ]
    return rows, "UTC", True, "Hyperliquid Testnet"


def series(symbol, source="yahoo", missing="fail") -> Series:
    rows, zone, daily, label = (yahoo if source == "yahoo" else hyperliquid)(symbol)
    today = datetime.now(ZoneInfo(zone)).date()
    oldest = today - timedelta(days=YEARS_OF_DAYS)
    bars, flawed = [], []
    for day, raw in rows:
        if day >= today or day < oldest:
            continue
        b = bar(day, raw)
        if b is None or (bars and day <= bars[-1].day):
            flawed.append(day.isoformat())
            continue
        bars.append(b)
    if flawed and missing == "fail":
        shown = ", ".join(flawed[:5]) + (" …" if len(flawed) > 5 else "")
        raise MissingData(
            f"{label} {symbol} has empty or inconsistent rows on {shown}. "
            "Choose missing='skip' to drop them, or another source."
        )
    if not bars or (today - bars[-1].day).days > (2 if daily else 6):
        last = bars[-1].day.isoformat() if bars else "none"
        raise MissingData(f"{label} {symbol} has no recent completed bar (last {last})")
    return Series(symbol, label, zone, daily, bars, flawed)


def history(symbol, source="yahoo", missing="fail") -> list[Bar]:
    return series(symbol, source, missing).bars


def latest(symbol):
    """Yahoo's latest regular-market price, delayed for some exchanges."""
    ticker = symbol + "-USD" if symbol in CRYPTO else symbol
    try:
        response = httpx.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/" + ticker,
            params={"range": "1d", "interval": "1d"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        response.raise_for_status()
        meta = response.json()["chart"]["result"][0]["meta"]
        price = Decimal(str(meta["regularMarketPrice"]))
        stamp = datetime.fromtimestamp(meta["regularMarketTime"], ZoneInfo("UTC"))
    except (httpx.HTTPError, LookupError, TypeError, ValueError, ArithmeticError):
        raise MissingData(f"Yahoo Finance has no live price for {ticker}") from None
    if meta.get("currency") != "USD":
        raise NotBuilt(f"{ticker} is quoted in {meta.get('currency')}")
    if not price.is_finite() or price <= 0:
        raise MissingData(f"Yahoo Finance price for {ticker} is invalid")
    return str(price), f"Yahoo Finance · {stamp:%Y-%m-%d %H:%M} UTC"


def search(query):
    """Tickers Yahoo associates with a name, theme or ticker."""
    try:
        response = httpx.get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": query, "quotesCount": 8, "newsCount": 0},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=httpx.Timeout(4.0, connect=2.0),
        )
        response.raise_for_status()
        data = response.json()
        quotes = data.get("quotes") if isinstance(data, dict) else None
    except (httpx.HTTPError, ValueError):
        raise Unavailable("Yahoo Finance search unavailable") from None
    return dict(
        query=query,
        source="Yahoo Finance search",
        matches=[
            {
                "symbol": q["symbol"],
                "name": q.get("shortname") or q.get("longname"),
                "type": q.get("quoteType"),
                "exchange": q.get("exchDisp") or q.get("exchange"),
            }
            for q in (quotes if isinstance(quotes, list) else [])
            if isinstance(q, dict) and q.get("symbol")
        ],
    )
