"""The Overview chart contract on fixed Yahoo responses. No network."""

import httpx
import pytest
from fastapi.testclient import TestClient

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


@pytest.fixture
def source(monkeypatch):
    """Answers each Yahoo request with the next queued response and records it."""
    monkeypatch.setattr(markets, "_cache", {})
    seen, queue = [], []

    def get(url, params, headers, timeout):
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
    # Failures are not cached: the next request asks the source again.
    assert (
        client.get(URL, params={"symbol": "NVDA", "range": "7D"}).status_code == status
    )
    assert len(seen) == 2


def test_non_json_reply_is_unreadable(client, monkeypatch):
    monkeypatch.setattr(markets, "_cache", {})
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
