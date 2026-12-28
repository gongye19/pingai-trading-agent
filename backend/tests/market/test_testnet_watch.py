"""Watchlist search and charts on a fixed Hyperliquid Testnet venue. No network."""

import threading
import time
from collections import Counter, deque

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.market import hyperliquid, markets, quotes

DIRECTORY = markets.directory  # The real one; conftest swaps in a fixed list.
CHART, SEARCH = "/api/v1/market/chart", "/api/v1/market/search"


def perp(name, **kw):
    return dict(name=name, szDecimals=2, maxLeverage=10, **kw)


METAS = [
    dict(universe=[perp("BTC"), perp("ETH"), perp("kPEPE")]),
    dict(universe=[perp("xyz:NVDA"), perp("xyz:XYZ100")], collateralToken=0),
    dict(universe=[perp("thin:NVDA", marginMode="strictIsolated")]),
    dict(universe=[perp("old:NVDA", isDelisted=True), perp("old:A B")]),
    dict(universe=[perp(f"big:T{i}") for i in range(25)]),
]
SPOT = dict(
    tokens=[
        dict(name="USDC", index=0, szDecimals=8),
        dict(name="PURR", index=1, szDecimals=0),
        dict(name="HFUN", index=2, szDecimals=2),
    ],
    universe=[
        dict(name="PURR/USDC", tokens=[1, 0], index=0, isCanonical=True),
        dict(name="@107", tokens=[2, 0], index=107, isCanonical=False),
    ],
)
RATE_LIMITED = httpx.HTTPStatusError(
    "busy", request=httpx.Request("POST", "http://x"), response=httpx.Response(429)
)
BARS = [  # open, high, low, close
    ("10", "11", "9", "10.5"),
    ("10.5", "12", "10", "11.5"),
    ("11.5", "11", "11.2", "11.6"),  # High below close: inconsistent, dropped.
    ("11.6", "12.4", "11.5", "12"),
]


@pytest.fixture
def venue(monkeypatch):
    """Answers Hyperliquid info requests from fixed data and records them."""
    calls, fail = [], {}
    monkeypatch.setattr(markets, "_cache", {})
    monkeypatch.setattr(markets, "directory", DIRECTORY)
    monkeypatch.setattr(quotes, "_loads", deque())
    monkeypatch.setattr(quotes, "_context_loads", deque())

    def info(kind, **params):
        calls.append((kind, params))
        if kind in fail:  # An error to raise or a reply to return instead.
            if isinstance(fail[kind], Exception):
                raise fail[kind]
            return fail[kind]
        if kind == "allPerpMetas":
            return METAS
        if kind == "metaAndAssetCtxs":
            dex = params["dex"]
            meta = dict(universe=[perp(dex + ":NVDA")])
            return [meta, [dict(dayNtlVlm="0")]]
        if kind == "spotMeta":
            return SPOT
        if kind == "candleSnapshot":
            req = params["req"]
            step = markets.INTERVALS[req["interval"]] * 1000
            start = req["startTime"]
            return [
                dict(
                    t=start + step * i,
                    T=start + step * (i + 1) - 1,
                    o=o,
                    h=h,
                    l=low,
                    c=c,
                    v="3",
                )
                for i, (o, h, low, c) in enumerate(BARS)
            ]
        raise AssertionError(kind)

    monkeypatch.setattr(hyperliquid, "info", info)
    return calls, fail


@pytest.fixture
def client():
    with TestClient(app, headers={"x-pingai": "workspace"}) as c:
        yield c


def ids(client, q):
    res = client.get(SEARCH, params={"q": q})
    assert res.status_code == 200, res.text
    return [m["id"] for m in res.json()["markets"]]


def test_search_lists_live_markets_with_exact_ids_best_first(client, venue):
    calls, _ = venue
    body = client.get(SEARCH, params={"q": " nvda "}).json()
    assert body["query"] == "nvda" and body["source"] == "Hyperliquid Testnet"
    # Delisted old:NVDA is left out; the builder dex with the shorter name comes first.
    xyz, thin = body["markets"]
    assert xyz == dict(
        id="hl:xyz:NVDA",
        coin="xyz:NVDA",
        name="xyz:NVDA",
        kind="perp",
        dex="xyz",
        quote="USDC",
        maxLeverage=10,
        isolatedOnly=False,
    )
    assert thin["id"] == "hl:thin:NVDA" and thin["isolatedOnly"] is True
    assert body["more"] == 0
    # Exact coin, then the main dex, then builder dexes, then spot.
    assert ids(client, "BTC") == ["hl:BTC"]
    assert ids(client, "xyz:") == ["hl:xyz:NVDA", "hl:xyz:XYZ100"]
    assert ids(client, "xyz nvda") == ["hl:xyz:NVDA"]
    assert ids(client, "pepe") == ["hl:kPEPE"]
    assert ids(client, "PURR") == ["hl:PURR/USDC"]
    spot = client.get(SEARCH, params={"q": "hfun"}).json()["markets"]
    assert [(m["id"], m["name"], m["kind"], m["quote"]) for m in spot] == [
        ("hl:@107", "HFUN/USDC", "spot", "USDC")
    ]
    assert Counter(k for k, _ in calls) == {
        "allPerpMetas": 1,
        "spotMeta": 1,
        "metaAndAssetCtxs": 2,
    }


def test_same_ticker_prefers_active_market_and_handles_missing_volume(client, venue):
    calls, fail = venue
    assert ids(client, "NVD") == ["hl:xyz:NVDA", "hl:thin:NVDA"]
    assert Counter(k for k, _ in calls) == {"allPerpMetas": 1, "spotMeta": 1}
    fail["metaAndAssetCtxs"] = [
        dict(universe=[perp("thin:NVDA")]),
        [dict(dayNtlVlm="90")],
    ]
    assert ids(client, "NVDA") == ["hl:thin:NVDA", "hl:xyz:NVDA"]
    assert ids(client, "nvda") == ["hl:thin:NVDA", "hl:xyz:NVDA"]
    assert len(calls) == 4
    fail["metaAndAssetCtxs"] = RATE_LIMITED
    markets._cache.clear()
    assert ids(client, "NVDA") == ["hl:xyz:NVDA", "hl:thin:NVDA"]


def test_search_caps_results_and_reports_none_as_empty(client, venue):
    body = client.get(SEARCH, params={"q": "big:"}).json()
    assert len(body["markets"]) == 20 and body["more"] == 5
    assert body["markets"][0]["id"] == "hl:big:T0"
    empty = client.get(SEARCH, params={"q": "zzz"})
    assert empty.status_code == 200 and empty.json() | {"query": ""} == dict(
        query="", source="Hyperliquid Testnet", markets=[], more=0
    )
    # Names outside the safe pattern are never offered.
    assert ids(client, "old") == []


@pytest.mark.parametrize("q", ["", " ", "a" * 41, "<b>", "nv;da", "x%y"])
def test_invalid_searches_never_reach_the_venue(client, venue, q):
    calls, _ = venue
    assert client.get(SEARCH, params={"q": q}).status_code == 422 and not calls


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (httpx.ConnectError("down"), "unreachable"),
        (RATE_LIMITED, "rate limit"),
    ],
)
def test_search_failures_are_503_and_not_cached(client, venue, error, detail):
    calls, fail = venue
    fail["allPerpMetas"] = error
    res = client.get(SEARCH, params={"q": "BTC"})
    assert res.status_code == 503 and detail in res.json()["detail"]
    del fail["allPerpMetas"]
    assert ids(client, "BTC") == ["hl:BTC"]


def test_concurrent_misses_load_the_directory_once(venue):
    calls, _ = venue
    gate = threading.Barrier(4)
    slow = hyperliquid.info

    def info(kind, **params):
        time.sleep(0.05)
        return slow(kind, **params)

    hyperliquid.info = info
    try:
        threads = [
            threading.Thread(target=lambda: (gate.wait(), markets.directory()))
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        hyperliquid.info = slow
    assert Counter(k for k, _ in calls) == {"allPerpMetas": 1, "spotMeta": 1}


def test_testnet_chart_charts_candles_for_the_exact_coin(client, venue):
    calls, _ = venue
    body = client.get(CHART, params={"symbol": "hl:xyz:NVDA"}).json()
    ((_, params),) = [c for c in calls if c[0] == "candleSnapshot"]
    req = params["req"]
    assert (req["coin"], req["interval"]) == ("xyz:NVDA", "5m")
    assert req["endTime"] - req["startTime"] == 288 * 300_000
    assert (body["symbol"], body["name"]) == ("hl:xyz:NVDA", "xyz:NVDA")
    assert (body["venue"], body["market"], body["currency"]) == (
        "hyperliquid-testnet",
        "perp",
        "USDC",
    )
    assert body["source"] == "Hyperliquid Testnet · candleSnapshot"
    assert (body["range"], body["interval"], body["dropped"]) == ("1D", "5m", 1)
    assert [p["price"] for p in body["points"]] == ["10.5", "11.5", "12"]
    assert [
        tuple(p[k] for k in ("open", "high", "low", "price")) for p in body["points"]
    ] == [BARS[i] for i in (0, 1, 3)]
    # Around-the-clock trading: compare with the range's first open, no previous close.
    assert body["previousClose"] is None
    assert (body["price"], body["open"], body["change"], body["changePct"]) == (
        "12",
        "10",
        "2",
        20.0,
    )
    assert (body["high"], body["low"]) == ("12.4", "9")
    end = req["startTime"] + 4 * 300_000
    assert body["asOf"] == markets.iso(end)
    # Testnet charts keep their own cache: never flagged, no Yahoo read time.
    assert body["stale"] is False and body["fetchedAt"] is None
    # A repeat within a minute is served from the cache.
    assert client.get(CHART, params={"symbol": "hl:xyz:NVDA"}).json() == body
    assert sum(k == "candleSnapshot" for k, _ in calls) == 1


@pytest.mark.parametrize(
    ("period", "interval", "count"),
    [("7D", "1h", 168), ("30D", "4h", 180), ("90D", "1d", 90), ("5Y", "1w", 260)],
)
def test_each_range_fits_one_candle_request(client, venue, period, interval, count):
    calls, _ = venue
    body = client.get(CHART, params={"symbol": "hl:BTC", "range": period}).json()
    req = calls[-1][1]["req"]
    assert req["interval"] == body["interval"] == interval
    step = markets.INTERVALS[interval] * 1000
    assert req["endTime"] - req["startTime"] == step * count


def test_spot_and_case_sensitive_coins_keep_their_identity(client, venue):
    calls, _ = venue
    spot = client.get(CHART, params={"symbol": "hl:@107"}).json()
    assert (spot["symbol"], spot["name"], spot["market"]) == (
        "hl:@107",
        "HFUN/USDC",
        "spot",
    )
    assert client.get(CHART, params={"symbol": "hl:kPEPE"}).status_code == 200
    res = client.get(CHART, params={"symbol": "hl:KPEPE"})
    assert res.status_code == 422 and "no live market KPEPE" in res.json()["detail"]
    coins = [p["req"]["coin"] for k, p in calls if k == "candleSnapshot"]
    assert coins == ["@107", "kPEPE"]


@pytest.mark.parametrize(
    "symbol", ["hl:old:NVDA", "hl:nope", "hl:", "hl:a b", "HL:BTC", "hl:" + "A" * 41]
)
def test_unlisted_or_malformed_markets_are_refused(client, venue, symbol):
    calls, _ = venue
    assert client.get(CHART, params={"symbol": symbol}).status_code == 422
    assert not any(k == "candleSnapshot" for k, _ in calls)


def test_no_candles_is_404_and_venue_failures_503(client, venue):
    _, fail = venue
    fail["candleSnapshot"] = []
    res = client.get(CHART, params={"symbol": "hl:BTC"})
    assert res.status_code == 404 and "no prices" in res.json()["detail"]
    fail["candleSnapshot"] = RATE_LIMITED
    res = client.get(CHART, params={"symbol": "hl:BTC"})
    assert res.status_code == 503 and "rate limit" in res.json()["detail"]
    del fail["candleSnapshot"]
    assert client.get(CHART, params={"symbol": "hl:BTC"}).status_code == 200


def test_chart_budget_refuses_new_loads_but_serves_the_cache(
    client, venue, monkeypatch
):
    calls, _ = venue
    monkeypatch.setattr(quotes, "BUDGET", 2)
    assert client.get(CHART, params={"symbol": "hl:BTC"}).status_code == 200
    assert client.get(CHART, params={"symbol": "hl:ETH"}).status_code == 200
    res = client.get(CHART, params={"symbol": "hl:kPEPE"})
    assert res.status_code == 503 and "chart limit" in res.json()["detail"]
    assert client.get(CHART, params={"symbol": "hl:BTC"}).status_code == 200
    assert sum(k == "candleSnapshot" for k, _ in calls) == 2
    # Loads older than a minute no longer count.
    quotes._loads[0] -= 61
    assert client.get(CHART, params={"symbol": "hl:kPEPE"}).status_code == 200


def test_search_is_local_only_and_documented(venue):
    calls, _ = venue
    with TestClient(app) as c:
        assert c.get(SEARCH, params={"q": "BTC"}).status_code == 403
        spec = c.get("/openapi.json").json()
    assert "/api/v1/market/search" in spec["paths"]
    chart = spec["components"]["schemas"]["Chart"]["properties"]
    assert chart["venue"]["enum"] == ["yahoo", "alpha-vantage", "hyperliquid-testnet"]
    assert not calls
