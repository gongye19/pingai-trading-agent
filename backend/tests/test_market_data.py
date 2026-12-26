"""The market data provider uses a fixed, offline Yahoo response."""

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import Mock

import pytest

from app import market_data
from app.market_data import MissingData, history


@pytest.fixture
def quote(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 22, 16, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(market_data, "datetime", Clock)
    data = {
        "meta": {"symbol": "ETH-USD", "currency": "USD"},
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
