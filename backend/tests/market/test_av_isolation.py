"""AV-03. Mix readers within one process, including after a host mode change."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest

from app.automation import alpha_vantage as av
from app.errors import Unavailable
from app.market import markets


@pytest.fixture
def requests(monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "offline-fixture-only")
    monkeypatch.setattr(markets, "_cache", {})
    monkeypatch.setattr(av, "_calls", deque())
    monkeypatch.setattr(av, "_day", [None, 0])
    monkeypatch.setattr(av, "_paused", [0.0])
    monkeypatch.setattr(av, "_premium", {})
    calls = []

    def get(url, *, params, **kwargs):
        assert str(url) == av.URL
        ticker = params["symbol"]
        calls.append((params["function"], ticker))
        payload = {
            "Symbol": ticker,
            "Name": ticker,
            "Currency": "USD",
            "ProfitMargin": "0.025",
            "MarketCapitalization": "1234567890123",
        }
        if params["function"] == "EARNINGS":
            payload = dict(
                symbol=ticker,
                quarterlyEarnings=[
                    dict(
                        fiscalDateEnding="2025-12-31",
                        reportedDate="2026-01-22",
                        reportedEPS="1.10",
                        surprisePercentage="2.5",
                    )
                ],
            )
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    return calls


def simultaneous(read, symbols):
    gate = Barrier(len(symbols), timeout=10)

    def start(symbol):
        gate.wait()
        return read(symbol)

    with ThreadPoolExecutor(max_workers=len(symbols)) as pool:
        return list(pool.map(start, symbols))


def test_cold_readers_share_each_function_only_with_same_symbol(requests):
    symbols = ["NVDA", "AMD"] * 5
    answers = simultaneous(av.fundamentals, symbols)
    assert sorted(requests) == [
        (fn, symbol) for fn in ("EARNINGS", "OVERVIEW") for symbol in ("AMD", "NVDA")
    ]
    for symbol, data in zip(symbols, answers, strict=True):
        assert data["symbol"] == data["profile"]["name"] == symbol
        assert data["profile"]["currency"] == "USD"
        assert data["metrics"]["marketCapitalization"] == "1234567890123"
        assert data["metrics"]["profitMargin"] == "0.025"
        assert data["quarterlyEarnings"][0]["surprisePercentage"] == "2.5"
        assert all(
            tag in data["source"] for tag in ("Alpha Vantage", "OVERVIEW", "EARNINGS")
        )


def test_parallel_readers_share_the_remaining_daily_budget(requests, monkeypatch):
    monkeypatch.setattr(av, "PER_DAY", 2)

    def read(symbol):
        try:
            return av.call("OVERVIEW", symbol=symbol)["Symbol"]
        except Unavailable:
            return None

    results = simultaneous(read, ["NVDA", "AMD", "AAPL", "GOOGL", "META", "MSFT"])
    assert len(requests) == 2
    assert sorted(filter(None, results)) == sorted(symbol for _, symbol in requests)


@pytest.mark.parametrize(
    "host", ["RAILWAY_AV_TEST", "PINGAI_PUBLIC_ORIGIN", "PINGAI_SERVICE_TOKEN"]
)
def test_public_host_never_reuses_local_answers_or_reads_settings(
    requests, monkeypatch, host
):
    av.fundamentals("NVDA")
    assert len(requests) == 2
    monkeypatch.setenv(host, "")
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY")
    monkeypatch.setattr(av, "local_env", lambda: pytest.fail("Read local settings"))
    for ticker in ("NVDA", "AMD"):
        with pytest.raises(Unavailable):
            av.fundamentals(ticker)
        with pytest.raises(Unavailable):
            av.news(ticker)
    assert len(requests) == 2
