"""OV-03. Exercise watchlist discovery and switching through the actual API."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from threading import Barrier
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.automation import alpha_vantage as av
from app.main import app
from app.market import alpha_prices, markets
from tests.api.test_public import HEADERS, configure
from tests.support.workspace import P

ROOT = P + "market/"
KEY = "offline-watch-fixture"
URL = "https://example.invalid/article/"


def alpha_reply(action, symbol, when):
    if action == "SYMBOL_SEARCH":
        quote = {
            "1. symbol": "NVDA",
            "2. name": "NVIDIA Corporation",
            "3. type": "Equity",
            "4. region": "United States",
            "8. currency": "USD",
        }
        return {
            "bestMatches": [quote | {"8. currency": "EUR", "1. symbol": "BAD"}, quote]
        }
    assert action == "NEWS_SENTIMENT"
    row = dict(
        title="Alpha " + symbol,
        url=URL + symbol,
        source="Fixture News",
        time_published=when.strftime("%Y%m%dT%H%M%S"),
        ticker_sentiment=[dict(ticker=symbol, relevance_score="0.8")],
    )
    return {
        "feed": [
            row | dict(ticker_sentiment=[dict(ticker="ZZZZ")], url=URL + "other"),
            row | dict(url="javascript:void(0)"),
            row | dict(url="https://["),
            row | dict(url="https://example.invalid:wrong/article"),
            row
            | dict(
                url=URL + "future",
                time_published=(when + timedelta(days=2)).strftime("%Y%m%dT%H%M%S"),
            ),
            row,
        ]
    }


def yahoo_search():
    quote = dict(
        symbol="NVDA",
        shortname="NVIDIA Corporation",
        quoteType="EQUITY",
        exchange="NMS",
    )
    return {"quotes": [quote]}


def rss(symbol, when):
    return f"""<rss version="2.0"><channel><title>Yahoo! Finance: {symbol} News</title>
    <link>https://finance.yahoo.com/quote/{symbol}/</link>
    <item><title>Missing date</title><link>{URL}missing</link></item>
    <item><title>Insecure</title><link>http://example.invalid/unsafe</link>
    <pubDate>{format_datetime(when, usegmt=True)}</pubDate></item>
    <item><title>Yahoo {symbol}</title><link>{URL}{symbol}</link>
    <pubDate>{format_datetime(when, usegmt=True)}</pubDate></item>
    </channel></rss>"""


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", "1")
    monkeypatch.setattr(markets, "_cache", {})
    alpha_prices.reset()
    state = SimpleNamespace(calls=[], alpha="ok", yahoo="ok")
    when = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=2)

    def get(url, params=None, **kw):
        req = httpx.Request("GET", url, params=params)
        query = req.url.params
        if url == av.URL:
            assert query["apikey"] == KEY
            action = query["function"]
            name = query.get("keywords") or query["tickers"]
            mode = state.alpha
        else:
            assert KEY not in str((url, params, kw))
            mode = state.yahoo
            if req.url.host == "feeds.finance.yahoo.com":
                assert req.url.path == "/rss/2.0/headline"
                action, name = "rss", query["s"]
            else:
                assert req.url.host == "query1.finance.yahoo.com"
                assert query.get("newsCount") == "0"
                action = "search"
                name = query["q"]
        state.calls.append((action, name))
        if mode == "timeout":
            raise httpx.ReadTimeout(KEY, request=req)
        if mode == "limit":
            return httpx.Response(429, request=req)
        if action == "rss":
            body = "<rss><channel/></rss>" if mode == "empty" else rss(name, when)
            if mode == "wrong":
                body = rss("MSFT", when)
            return httpx.Response(200, text=body, request=req)
        payload = alpha_reply(action, name, when) if url == av.URL else yahoo_search()
        if mode == "empty":
            payload = dict.fromkeys(payload, [])
        elif mode == "malformed":
            payload = dict.fromkeys(payload, "unreadable")
        return httpx.Response(200, json=payload, request=req)

    monkeypatch.setattr(httpx, "get", get)
    yield state
    alpha_prices.reset()


def read(client, route, value, status=200):
    response = client.get(
        ROOT + route, params={"symbol" if route == "news" else "q": value}
    )
    assert KEY not in response.text
    assert response.status_code == status, response.text
    return response.json()


def check_story(client, symbol, venue):
    data = read(client, "news", symbol)
    assert data["venue"] == venue and data["symbol"] == symbol
    source = "Yahoo" if venue == "yahoo" else "Alpha"
    assert source in data["source"]
    (article,) = data["results"]
    assert article["title"] == source + " " + symbol and article["publisher"]
    assert article["url"] == URL + symbol
    assert datetime.fromisoformat(article["published"]) <= datetime.now(UTC)


@pytest.mark.parametrize("railway", [True, False])
def test_search_and_news_do_not_reuse_local_data_on_public_hosts(
    clients, feed, monkeypatch, railway
):
    local = clients[0]
    result = read(local, "symbols", "Nvidia")
    assert result["venue"] == "alpha-vantage"
    (row,) = result["results"]
    assert row["symbol"] == "NVDA" and row["name"] == "NVIDIA Corporation"
    check_story(local, row["symbol"], "alpha-vantage")
    configure(monkeypatch)
    if railway:
        monkeypatch.setenv("RAILWAY_OV_TEST", "")
    monkeypatch.setattr(av, "local_env", lambda: pytest.fail("Read local settings"))
    feed.calls.clear()
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as guest:
        guest.post(P + "identity").raise_for_status()
        assert read(guest, "symbols", "Nvidia")["venue"] == "yahoo"
        check_story(guest, "NVDA", "yahoo")
        check_story(guest, "SPY", "yahoo")
    assert [fn for fn, _ in feed.calls] == ["search", "rss", "rss"]


@pytest.mark.parametrize("route,value", [("symbols", "Nvidia"), ("news", "NVDA")])
@pytest.mark.parametrize("mode", ["empty", "timeout", "fallback"])
def test_distinguish_no_matches_from_provider_failure(
    clients, feed, route, value, mode
):
    if mode != "fallback":
        feed.alpha = feed.yahoo = mode
    if mode == "timeout":
        read(clients[0], route, value, 503)
    elif mode == "empty":
        assert read(clients[0], route, value)["results"] == []
    else:
        feed.alpha = "timeout"
        data = read(clients[0], route, value)
        assert data["results"] and data["venue"] == "yahoo" and data["fallbackReason"]


@pytest.mark.parametrize("route,value", [("symbols", "Nvidia"), ("news", "NVDA")])
@pytest.mark.parametrize("alpha", ["empty", "malformed"])
def test_fallback_timeout_preserves_only_valid_empty_results(
    clients, feed, route, value, alpha
):
    feed.alpha, feed.yahoo = alpha, "timeout"
    if alpha == "empty":
        data = read(clients[0], route, value)
        assert data["venue"] == "alpha-vantage" and data["results"] == []
        assert "Alpha Vantage" in data["source"]
    else:
        read(clients[0], route, value, 503)
    assert len(feed.calls) == 2


@pytest.mark.parametrize("timeout", [False, True])
def test_burst_keeps_news_separate_by_symbol(clients, feed, timeout):
    gate = Barrier(8, timeout=10)
    if timeout:
        feed.alpha = "timeout"

    def request(i):
        gate.wait()
        check_story(
            clients[i % 2],
            "NVDA" if i % 2 else "SPY",
            "yahoo" if timeout else "alpha-vantage",
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(request, range(8)))
    expected = [("NEWS_SENTIMENT", "NVDA"), ("NEWS_SENTIMENT", "SPY")]
    if timeout:
        expected += [("rss", "NVDA"), ("rss", "SPY")]
    assert Counter(feed.calls) == Counter(expected)


def test_wrong_yahoo_channel_cannot_supply_coin_news(clients, feed):
    feed.alpha, feed.yahoo = "limit", "wrong"
    data = read(clients[0], "news", "BTC")
    assert feed.calls == [("NEWS_SENTIMENT", "CRYPTO:BTC"), ("rss", "BTC-USD")]
    assert data["venue"] == "yahoo" and data["symbol"] == "BTC"
    assert data["results"] == []


def test_rate_limit_and_recovery_across_symbols(clients, feed, monkeypatch):
    seconds = [av.time.monotonic()]
    clock = SimpleNamespace(monotonic=lambda: seconds[0])
    monkeypatch.setattr(av, "time", clock)
    monkeypatch.setattr(alpha_prices, "clock", clock)
    feed.alpha = "limit"
    check_story(clients[0], "NVDA", "yahoo")
    feed.alpha = "ok"
    seconds[0] += 59
    check_story(clients[1], "AAPL", "yahoo")
    seconds[0] += 2
    check_story(clients[0], "NVDA", "alpha-vantage")
    assert feed.calls == [
        ("NEWS_SENTIMENT", "NVDA"),
        ("rss", "NVDA"),
        ("rss", "AAPL"),
        ("NEWS_SENTIMENT", "NVDA"),
    ]


def test_testnet_lookup_is_not_public_news(clients, feed):
    client = clients[0]
    result = read(client, "search", "ETH")
    assert any(r["id"] == "hl:ETH" for r in result["markets"])
    response = client.get(ROOT + "news", params={"symbol": "hl:ETH"})
    assert response.status_code in {400, 422}
    assert not feed.calls


@pytest.mark.parametrize("symbol", ["BTC", "ETH-USD"])
@pytest.mark.parametrize("premium", [True, False])
def test_crypto_story_targets_the_coin_and_retains_the_selected_code(
    clients, feed, monkeypatch, symbol, premium
):
    if not premium:
        monkeypatch.delenv("ALPHA_VANTAGE_PREMIUM")
    data = read(clients[0], "news", symbol)
    base = symbol.removesuffix("-USD")
    provider, code = (
        ("NEWS_SENTIMENT", "CRYPTO:" + base) if premium else ("rss", base + "-USD")
    )
    assert feed.calls == [(provider, code)]
    assert data["symbol"] == symbol
    (article,) = data["results"]
    assert article["url"] == URL + code
