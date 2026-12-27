"""The market data provider uses a fixed, offline Yahoo response."""

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.errors import NotBuilt
from app.market import market_data
from app.market.market_data import MissingData, history, series


@pytest.fixture
def quote(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 22, 16, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(market_data, "datetime", Clock)
    data = {
        "meta": {
            "symbol": "ETH-USD",
            "currency": "USD",
            "instrumentType": "CRYPTOCURRENCY",
            "exchangeTimezoneName": "UTC",
        },
        "timestamp": [
            int(datetime(2026, 12, day, tzinfo=UTC).timestamp()) for day in (21, 22)
        ],
        "indicators": {
            "quote": [
                {
                    "open": [101, 102],
                    "low": [98, 95],
                    "high": [105, 105],
                    "close": [102.25, 99],
                }
            ]
        },
    }
    request = Mock()
    request.return_value.json.return_value = {"chart": {"result": [data]}}
    monkeypatch.setattr(market_data.httpx, "get", request)
    return data


def test_only_completed_daily_bars(quote):
    bars = history("ETH")
    assert len(bars) == 1
    assert bars[0].day == date(2026, 12, 21)
    assert bars[0].close == Decimal("102.25")
    assert market_data.httpx.get.call_args.args[0].endswith("/ETH-USD")


@pytest.mark.parametrize("high", [None, 100, "Infinity", "NaN"])
def test_invalid_ohlc_cannot_reach_the_ledger(quote, high):
    quote["indicators"]["quote"][0]["high"][0] = high
    with pytest.raises(MissingData):
        history("ETH")


def test_reject_another_symbol(quote):
    with pytest.raises(MissingData):
        history("BTC")


def test_flawed_rows_are_named_and_the_plan_chooses(quote):
    quote["timestamp"].insert(0, int(datetime(2026, 12, 20, tzinfo=UTC).timestamp()))
    for values in quote["indicators"]["quote"][0].values():
        values.insert(0, 100)
    quote["indicators"]["quote"][0]["close"][1] = None
    with pytest.raises(MissingData, match="2026-12-21.*missing='skip'"):
        history("ETH")
    data = series("ETH", missing="skip")
    assert [b.day for b in data.bars] == [date(2026, 12, 20)]
    assert data.skipped == ["2026-12-21"] and data.daily and data.zone == "UTC"


def test_stock_sessions_use_the_exchange_zone_and_usd_only(quote):
    quote["meta"] = {
        "symbol": "XBI",
        "currency": "USD",
        "instrumentType": "ETF",
        "exchangeTimezoneName": "America/New_York",
    }
    data = series("XBI")
    # UTC-midnight stamps fall on the previous New York day.
    assert not data.daily
    assert [b.day for b in data.bars] == [date(2026, 12, 20), date(2026, 12, 21)]
    quote["meta"] = {"symbol": "0700.HK", "currency": "HKD"}
    with pytest.raises(NotBuilt):
        history("0700.HK")
