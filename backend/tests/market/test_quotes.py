"""The Overview chart contract on fixed Yahoo responses. No network."""

import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient

from app.errors import NotFound, Unavailable
from app.main import app
from app.market import markets, quotes

URL = "/api/v1/market/chart"
T0 = 1_798_329_600  # 2026-12-27 00:00 UTC


def yahoo(bars, currency="USD", kind="EQUITY", stamps=None, **meta):
    """A Yahoo chart reply; each bar is (open, high, low, close) or None values."""
    columns = list(zip(*bars, strict=True)) if bars else [[], [], [], []]
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": currency,
                        "symbol": "NVDA",
                        "instrumentType": kind,
                        "longName": "NVIDIA Corporation",
                        "regularMarketPrice": 184.62,
                        "regularMarketTime": T0 + 3600,
                        "chartPreviousClose": 179.52,
                    }
                    | meta,
                    "timestamp": stamps or [T0 + 300 * i for i in range(len(bars))],
                    "indicators": {
                        "quote": [
                            dict(
                                zip(
                                    ("open", "high", "low", "close"),
                                    map(list, columns),
                                    strict=True,
                                )
                            )
                        ]
                    },
                }
            ]
        }
    }


class Later:
    """Holds background reads until the test runs them."""

    def __init__(self):
        self.jobs = []

    def submit(self, fn, *args):
        self.jobs.append((fn, args))

    def run(self):
        while self.jobs:
            fn, args = self.jobs.pop(0)
            fn(*args)


@pytest.fixture
def now(monkeypatch):
    """The cache clock, in seconds; tests move it forward."""
    moment = [1000.0]
    monkeypatch.setattr(quotes, "clock", lambda: moment[0])
    return moment


@pytest.fixture
def later(monkeypatch):
    held = Later()
    monkeypatch.setattr(quotes, "_refresher", held)
    return held


@pytest.fixture
def source(monkeypatch):
    """Answers each Yahoo request with the next queued response and records it."""
    monkeypatch.setattr(markets, "_cache", {})
    monkeypatch.setattr(quotes, "_kept", OrderedDict())
    monkeypatch.setattr(quotes, "_reading", {})
    monkeypatch.setattr(quotes, "_queued", set())
    seen, queue = [], []

    def get(url, params, headers, timeout):
        assert timeout is quotes.TIMEOUT
        seen.append((url, params))
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(quotes.httpx, "get", get)
    return seen, queue


@pytest.fixture
def client():
    with TestClient(app, headers={"x-pingai": "workspace"}) as c:
        yield c


def test_chart_returns_source_bars_with_decimal_strings(client, source):
    seen, queue = source
    bars = [
        (179.9, 181.0, 179.4, 180.1),
        (None, None, None, None),  # Empty: dropped, never filled.
        (180.1, 183.5, 180.0, 183.2),
        (183.2, 182.0, 183.0, 184.0),  # High below close: inconsistent, dropped.
        (183.2, 185.47, 182.9, 184.0),
    ]
    queue.append((200, yahoo(bars)))
    body = client.get(URL, params={"symbol": "nvda"}).json()
    assert body["symbol"] == "NVDA" and body["name"] == "NVIDIA Corporation"
    assert (body["market"], body["range"], body["interval"]) == ("stocks", "1D", "5m")
    assert (body["venue"], body["currency"]) == ("yahoo", "USD")
    assert body["source"] == quotes.SOURCE and body["dropped"] == 2
    assert [p["price"] for p in body["points"]] == ["180.1", "183.2", "184.0"]
    assert body["points"][0]["t"] == "2026-12-27T00:00:00Z"
    assert body["asOf"] == "2026-12-27T01:00:00Z"
    # 1D compares the latest price with the previous close.
    assert (body["price"], body["previousClose"], body["change"]) == (
        "184.62",
        "179.52",
        "5.10",
    )
    assert body["changePct"] == 2.84
    # Open, high and low are the bars' own, not closes.
    assert (body["open"], body["high"], body["low"]) == ("179.9", "185.47", "179.4")
    ((url, params),) = seen
    assert url.endswith("/NVDA") and params == {"interval": "5m", "range": "1d"}
    # A repeat within the cache window does not call the source again.
    assert client.get(URL, params={"symbol": "NVDA"}).json() == body and len(seen) == 1


def test_longer_ranges_compare_with_their_first_close_and_map_crypto(client, source):
    seen, queue = source
    bars = [(89000, 91000, 88000, 90000), (90000, 96000, 89500, 95000)]
    reply = yahoo(bars, kind="CRYPTOCURRENCY", longName=None, shortName=None)
    queue.append((200, reply))
    body = client.get(URL, params={"symbol": "BTC", "range": "30D"}).json()
    assert body["market"] == "crypto" and body["name"] == "BTC"
    assert body["interval"] == "60m" and body["change"] == "-89815.38"
    ((url, params),) = seen
    assert url.endswith("/BTC-USD") and params["interval"] == "60m"
    assert params["period2"] - params["period1"] == 30 * 86400
    queue.append((200, yahoo(bars, regularMarketPrice=None, regularMarketTime="x")))
    five = client.get(URL, params={"symbol": "NVDA", "range": "5Y"}).json()
    # Without a live price the last close is the price, stamped at its bar.
    assert (five["price"], five["change"], five["changePct"]) == ("95000", "5000", 5.56)
    assert five["asOf"] == "2026-12-27T00:05:00Z" and five["interval"] == "1wk"


@pytest.mark.parametrize(
    "params",
    [
        {"symbol": "xyz:NVDA"},
        {"symbol": "NVDA", "range": "All"},
        {"symbol": "NVDA", "range": "2D"},
        {"symbol": ""},
        {"symbol": "A" * 17},
        {"range": "1D"},
    ],
)
def test_invalid_requests_never_reach_the_source(client, source, params):
    seen, _ = source
    assert client.get(URL, params=params).status_code == 422 and not seen


@pytest.mark.parametrize(
    ("reply", "status", "detail"),
    [
        ((200, yahoo([])), 404, "no prices"),
        ((200, yahoo([(None, None, None, 1.0)])), 404, "no prices"),
        ((200, yahoo([(1, 1, 1, 1)], stamps=["soon"])), 404, "no prices"),
        ((200, yahoo([(1, 1, 1, 1)], stamps=[10**20])), 404, "no prices"),
        ((200, {"chart": {"result": None}}), 404, "no chart"),
        ((200, {"chart": {"result": [[]]}}), 503, "unreadable"),
        ((200, {"chart": {"result": [{"meta": "x"}]}}), 503, "unreadable"),
        (
            (
                200,
                {"chart": {"result": [{"meta": {"currency": "USD"}, "timestamp": 1}]}},
            ),
            503,
            "unreadable",
        ),
        ((200, yahoo([(1, 1, 1, 1)], stamps=[T0, T0 + 1])), 503, "unreadable"),
        ((200, yahoo([(1, 1, 1, 1)], currency="EUR")), 422, "USD"),
        ((404, {}), 404, "no chart"),
        ((429, {}), 503, "rate limit"),
        ((500, {}), 503, "error"),
        (httpx.ConnectError("down"), 503, "unreachable"),
    ],
)
def test_empty_malformed_and_failed_sources_are_reported_not_filled(
    client, source, reply, status, detail
):
    seen, queue = source
    queue.extend([reply, reply])
    res = client.get(URL, params={"symbol": "NVDA", "range": "7D"})
    assert res.status_code == status and detail in res.json()["detail"]
    again = client.get(URL, params={"symbol": "NVDA", "range": "7D"})
    assert again.status_code == status
    assert again.json()["detail"] == res.json()["detail"]
    # A refused ticker or currency answers again without asking; a failed read
    # (503) is not kept, so the next request asks the source again.
    assert len(seen) == (2 if status == 503 else 1)


def test_non_json_reply_is_unreadable(client, monkeypatch):
    monkeypatch.setattr(quotes, "_kept", OrderedDict())
    monkeypatch.setattr(
        quotes.httpx,
        "get",
        lambda url, **_: httpx.Response(
            200, text="<html>", request=httpx.Request("GET", url)
        ),
    )
    res = client.get(URL, params={"symbol": "NVDA"})
    assert res.status_code == 503 and "unreadable" in res.json()["detail"]


def test_chart_is_local_only_and_documented(source):
    with TestClient(app) as c:
        assert c.get(URL, params={"symbol": "NVDA"}).status_code == 403
        spec = c.get("/openapi.json").json()
    assert "/api/v1/market/chart" in spec["paths"]
    assert not source[0]


BARS = [(179.9, 181.0, 179.4, 180.1), (180.1, 185.0, 180.0, 184.0)]


def test_btc_and_btc_usd_share_one_read_and_keep_their_own_symbol(client, source):
    seen, queue = source
    queue.append((200, yahoo(BARS, kind="CRYPTOCURRENCY")))
    first = client.get(URL, params={"symbol": "BTC"}).json()
    second = client.get(URL, params={"symbol": "BTC-USD"}).json()
    assert (first["symbol"], second["symbol"]) == ("BTC", "BTC-USD")
    assert first["points"] == second["points"] and len(seen) == 1
    assert client.get(URL, params={"symbol": "BTC"}).json()["symbol"] == "BTC"


def test_callers_waiting_on_one_failed_read_share_it_and_retry_asks_again(
    source, monkeypatch
):
    calls = []

    def fetch(ticker, window):
        calls.append(ticker)
        time.sleep(0.2)
        raise Unavailable("Yahoo Finance unreachable")

    monkeypatch.setattr(quotes, "fetch", fetch)
    start = Barrier(5)

    def ask(_):
        start.wait()
        try:
            return quotes.chart("RIVN", "1D").symbol
        except Unavailable as exc:
            return exc.detail

    with ThreadPoolExecutor(5) as pool:
        answers = list(pool.map(ask, range(5)))
    assert answers == ["Yahoo Finance unreachable"] * 5 and calls == ["RIVN"]
    with pytest.raises(Unavailable):
        quotes.chart("RIVN", "1D")
    assert len(calls) == 2 and not quotes._kept


def test_refused_ticker_answers_from_a_plain_record_for_five_minutes(
    client, source, now
):
    seen, queue = source
    queue.extend([(404, {}), (200, yahoo(BARS))])
    assert client.get(URL, params={"symbol": "ZZZZ"}).status_code == 404
    now[0] += quotes.REFUSED - 1
    assert client.get(URL, params={"symbol": "ZZZZ"}).status_code == 404
    assert len(seen) == 1
    # The kept refusal is its class and text, never an exception with a traceback.
    ((_, refusal),) = quotes._kept.values()
    assert refusal == (NotFound, "Yahoo Finance has no chart for ZZZZ")
    now[0] += 2
    assert client.get(URL, params={"symbol": "ZZZZ"}).status_code == 200
    assert len(seen) == 2


def test_expired_chart_is_served_at_once_flagged_when_stale_and_renewed_once(
    client, source, now, later
):
    seen, queue = source
    queue.append((200, yahoo(BARS)))
    fresh = client.get(URL, params={"symbol": "NVDA"}).json()
    assert fresh["stale"] is False and fresh["fetchedAt"]
    # Past its 60 second refresh time but within the grace: current, renewed behind.
    now[0] += 61
    served = client.get(URL, params={"symbol": "NVDA"}).json()
    assert served == fresh and len(later.jobs) == 1 and len(seen) == 1
    # Repeated requests queue no second read while one is waiting.
    client.get(URL, params={"symbol": "NVDA"})
    assert len(later.jobs) == 1
    queue.append((200, yahoo(BARS, regularMarketPrice=190.0)))
    later.run()
    renewed = client.get(URL, params={"symbol": "NVDA"}).json()
    assert renewed["price"] == "190.0" and renewed["stale"] is False
    assert renewed["fetchedAt"] >= fresh["fetchedAt"] and len(seen) == 2
    # More than 2 minutes past the refresh time the copy says it is stale.
    now[0] += 60 + quotes.GRACE + 1
    old = client.get(URL, params={"symbol": "NVDA"}).json()
    assert old["stale"] is True and old["price"] == "190.0"
    assert old["fetchedAt"] == renewed["fetchedAt"] and len(later.jobs) == 1
    # Past the hold the request waits for a fresh read instead.
    later.jobs.clear()
    quotes._queued.clear()
    now[0] += quotes.HOLD
    queue.append((200, yahoo(BARS, regularMarketPrice=195.0)))
    current = client.get(URL, params={"symbol": "NVDA"}).json()
    assert current["price"] == "195.0" and current["stale"] is False
    assert not later.jobs and len(seen) == 3


def test_failed_background_read_keeps_the_copy_flagged_until_the_hold(
    client, source, now, monkeypatch
):
    seen, queue = source
    queue.append((200, yahoo(BARS)))
    fresh = client.get(URL, params={"symbol": "NVDA"}).json()
    held = Later()
    monkeypatch.setattr(quotes, "_refresher", held)
    now[0] += 60 + quotes.GRACE + 1
    queue.append(httpx.ConnectError("down"))
    old = client.get(URL, params={"symbol": "NVDA"}).json()
    held.run()
    assert old["stale"] is True and old["price"] == fresh["price"]
    assert len(seen) == 2 and not quotes._queued
    queue.append(httpx.ConnectError("down"))
    assert client.get(URL, params={"symbol": "NVDA"}).json()["stale"] is True
    held.run()
    assert len(seen) == 3


def test_kept_charts_are_capped_oldest_first(client, source, monkeypatch):
    seen, queue = source
    monkeypatch.setattr(quotes, "KEPT", 3)
    for ticker in ("AAA", "BBB", "CCC", "DDD"):
        queue.append((200, yahoo(BARS)))
        assert client.get(URL, params={"symbol": ticker}).status_code == 200
    assert list(quotes._kept) == ["BBB:1D", "CCC:1D", "DDD:1D"]
