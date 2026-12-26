"""Fetch and validate Yahoo Finance daily bars before starting a replay."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from .contracts import CRYPTO, Symbol


class MissingData(ValueError):
    pass


@dataclass(frozen=True)
class Bar:
    day: date
    opening: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


def history(symbol: Symbol) -> list[Bar]:
    coin = symbol in CRYPTO
    ticker = symbol + "-USD" if coin else symbol
    zone = ZoneInfo("UTC" if coin else "America/New_York")
    today = datetime.now(zone).date()
    try:
        response = httpx.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/" + ticker,
            params={"range": "5y", "interval": "1d"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=12,
        )
        response.raise_for_status()
        data = response.json()["chart"]["result"][0]
        if (
            data["meta"]["symbol"].upper() != ticker
            or data["meta"]["currency"] != "USD"
        ):
            raise MissingData()
        values = data["indicators"]["quote"][0]
        bars = []
        for i, ts in enumerate(data["timestamp"]):
            day = datetime.fromtimestamp(ts, zone).date()
            if day >= today or day < today - timedelta(days=1300):
                continue
            row = [values[k][i] for k in ("open", "high", "low", "close")]
            if None in row:
                raise MissingData()
            o, h, low, c = (Decimal(str(x)) for x in row)
            if not all(value.is_finite() for value in (o, h, low, c)):
                raise MissingData()
            if not (0 < low <= min(o, c) <= max(o, c) <= h) or (
                bars and day <= bars[-1].day
            ):
                raise MissingData()
            bars.append(Bar(day, o, h, low, c))
        if not bars or (today - bars[-1].day).days > (2 if coin else 6):
            raise MissingData()
        return bars
    except (
        httpx.HTTPError,
        LookupError,
        TypeError,
        AttributeError,
        OSError,
        ArithmeticError,
        ValueError,
    ) as exc:
        raise MissingData("Historical data unavailable or incomplete") from exc
