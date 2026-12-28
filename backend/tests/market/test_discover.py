"""Watchlist listings and news, Alpha Vantage first, Yahoo behind it. Fixed replies,
no network, no key."""

import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace

import httpx
import pytest

from app import main
from app.automation import alpha_vantage as av
from app.conversation import reads
from app.errors import Invalid, Unavailable
from app.market import alpha_prices, discover, market_data, markets

KEY = "TESTKEY0123456789"
NOW = datetime.now(UTC).replace(microsecond=0)


def stamp(delta):
    return (NOW + delta).strftime("%Y%m%dT%H%M%S")


def story(title, ticker, delta=timedelta(hours=-2), url=None):
    return {
        "title": title,
        "url": url or f"https://news.example/{title.replace(' ', '-')}",
        "time_published": stamp(delta),
        "source": "Example Wire",
        "ticker_sentiment": [{"ticker": ticker, "relevance_score": "0.9"}],
    }


def rss(*items, extra=b""):
    rows = "".join(
        "<item>"
        + (f"<title>{t}</title>" if t else "")
        + f"<link>{u}</link><pubDate>{d}</pubDate>"
        + (f"<source>{p}</source>" if p else "")
        + "</item>"
        for t, u, d, p in items
    )
    body = f'<?xml version="1.0"?><rss><channel>{rows}</channel></rss>'
    return extra + body.encode()


def dated(delta):
    return format_datetime(NOW + delta)


SEARCH = {
    "bestMatches": [
        {
            "1. symbol": "BRK.B",
            "2. name": "Berkshire Hathaway Inc",
            "3. type": "Equity",
            "4. region": "United States",
            "8. currency": "USD",
        },
        {
            "1. symbol": "BTC",
            "2. name": "Grayscale Bitcoin Mini Trust",
            "3. type": "ETF",
            "4. region": "United States",
            "8. currency": "USD",
        },
    ]
}
YAHOO = [
    {"symbol": "BTC-USD", "name": "Bitcoin USD", "type": "CRYPTOCURRENCY"},
    {"symbol": "BTC-EUR", "name": "Bitcoin EUR", "type": "CRYPTOCURRENCY"},
    {"symbol": "BTC", "name": "Grayscale Bitcoin Mini Trust", "type": "ETF"},
    {"symbol": "NVD.DE", "name": "NVIDIA", "type": "EQUITY"},
    {"symbol": "GC=F", "name": "Gold", "type": "FUTURE"},
    {"symbol": "NVDA", "name": "NVIDIA Corporation", "type": "EQUITY"},
    {"symbol": "NVDA", "name": "NVIDIA Corporation", "type": "EQUITY"},
]


@pytest.fixture
def sources(monkeypatch):
    """Alpha Vantage prices and Premium on, fixed replies per function and a fixed
    Yahoo feed and search behind them. Records every request."""
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", "1")
    monkeypatch.setattr(markets, "_cache", {})
    alpha_prices.reset()
    replies = {
        "SYMBOL_SEARCH": SEARCH,
        "NEWS_SENTIMENT": {
            "feed": [
                story("Chips rise", "NVDA"),
                story(
                    "Chips rise again", "NVDA", url="https://news.example/Chips-rise"
                ),
                story("Plain link", "NVDA", url="http://news.example/plain"),
                story("Hidden user", "NVDA", url="https://user@news.example/x"),
                story("Not yet", "NVDA", delta=timedelta(minutes=30)),
                story("Other ticker", "AMD"),
                story("Coin up", "CRYPTO:BTC"),
            ]
        },
    }
    feed = {
        "body": rss(
            (
                "Yahoo story",
                "https://finance.example/a",
                dated(-timedelta(hours=1)),
                None,
            )
        )
    }
    asked, yahoo, searched = [], [], []

    def get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        request = httpx.Request("GET", url)
        assert follow_redirects is False
        if url == av.URL:
            asked.append(params)
            reply = replies[params["function"]]
            if isinstance(reply, Exception):
                raise reply
            status, body = reply if isinstance(reply, tuple) else (200, reply)
            return httpx.Response(status, json=body, request=request)
        assert url == discover.RSS and headers["User-Agent"]
        yahoo.append(params["s"])
        if isinstance(feed["body"], Exception):
            raise feed["body"]
        return httpx.Response(200, content=feed["body"], request=request)

    def search(query):
        searched.append(query)
        if isinstance(feed.get("search"), Exception):
            raise feed["search"]
        return {"query": query, "source": "Yahoo Finance search", "matches": YAHOO}

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(market_data, "search", search)
    return SimpleNamespace(
        replies=replies, feed=feed, asked=asked, yahoo=yahoo, searched=searched
    )


def test_listings_are_chartable_and_never_a_stock_under_a_coin_ticker(sources):
    found = discover.symbols("berkshire")
    assert (found.venue, found.source, found.fallbackReason) == (
        "alpha-vantage",
        "Alpha Vantage · SYMBOL_SEARCH",
        None,
    )
    assert [(r.symbol, r.type) for r in found.results] == [("BRK-B", "Equity")]
    sources.replies["SYMBOL_SEARCH"] = {"bestMatches": SEARCH["bestMatches"][1:]}
    found = discover.symbols("bitcoin")  # Only a fund under BTC: Yahoo answers.
    assert (found.venue, found.fallbackReason) == ("yahoo", "no_data")
    assert [r.symbol for r in found.results] == ["BTC-USD", "NVDA"]


def test_listings_fall_back_to_yahoo_and_fail_only_when_both_do(sources):
    sources.replies["SYMBOL_SEARCH"] = (500, {})
    found = discover.symbols("nvidia")
    assert (found.venue, found.fallbackReason) == ("yahoo", "unavailable")
    alpha_prices.reset()
    sources.feed["search"] = Unavailable("Yahoo Finance search unavailable")
    with pytest.raises(Unavailable) as error:
        discover.symbols("nvidia corp")
    assert "Yahoo" not in str(error.value.detail) and KEY not in str(error.value)


def test_listings_without_alpha_vantage_never_ask_it(sources, monkeypatch):
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    found = discover.symbols("nvidia")
    assert found.venue == "yahoo" and found.fallbackReason is None
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_ID", "x")  # A public host.
    assert discover.symbols("nvidia").venue == "yahoo"
    assert not sources.asked


@pytest.mark.parametrize("text", ["hl:BTC", "https://x.example", "a@b.example", ""])
def test_listings_refuse_testnet_markets_and_addresses(sources, text):
    with pytest.raises(Invalid):
        discover.symbols(text)
    assert not sources.asked and not sources.searched


def test_news_keeps_tagged_https_articles_dated_up_to_now(sources):
    found = discover.news("nvda")
    assert (found.symbol, found.venue, found.source, found.fallbackReason) == (
        "NVDA",
        "alpha-vantage",
        "Alpha Vantage · NEWS_SENTIMENT",
        None,
    )
    assert [a.title for a in found.results] == ["Chips rise"]
    row = found.results[0]
    assert row.publisher == "Example Wire" and row.published.utcoffset() == timedelta(0)
    assert sources.asked[0]["tickers"] == "NVDA"


@pytest.mark.parametrize("symbol", ["BTC", "BTC-USD"])
def test_coin_news_is_the_coin_never_a_fund_and_shared_with_chat(sources, symbol):
    found = discover.news(symbol)
    assert found.symbol == symbol and [a.title for a in found.results] == ["Coin up"]
    assert [p["tickers"] for p in sources.asked] == ["CRYPTO:BTC"]
    deps = SimpleNamespace(deps=reads.Deps("q"))
    chat = asyncio.run(reads.news(deps, "BTC"))
    assert chat["symbol"] == "CRYPTO:BTC" and len(sources.asked) == 1


def test_news_falls_back_to_yahoo_rss_with_the_reason(sources):
    sources.replies["NEWS_SENTIMENT"] = {"Note": "rate limit per minute"}
    sources.feed["body"] = rss(
        ("Kept", "https://finance.example/k", dated(-timedelta(hours=1)), "Wire"),
        ("No source", "https://finance.example/n", dated(-timedelta(hours=2)), None),
        ("Script", "javascript:alert(1)", dated(-timedelta(hours=1)), None),
        ("Later", "https://finance.example/l", dated(timedelta(hours=1)), None),
        (
            "No zone",
            "https://finance.example/z",
            "Mon, 28 Dec 2026 10:00:00 -0000",
            None,
        ),
        ("", "https://finance.example/e", dated(-timedelta(hours=1)), None),
    )
    found = discover.news("BTC")
    assert (found.venue, found.fallbackReason, found.symbol) == (
        "yahoo",
        "limit",
        "BTC",
    )
    assert [(a.title, a.publisher) for a in found.results] == [
        ("Kept", "Wire"),
        ("No source", "Yahoo Finance"),
    ]
    assert sources.yahoo == ["BTC-USD"]


def test_news_without_premium_or_for_other_tickers_reads_yahoo(sources, monkeypatch):
    found = discover.news("BRK-B")
    assert (found.venue, found.fallbackReason) == ("yahoo", "unsupported_symbol")
    monkeypatch.delenv("ALPHA_VANTAGE_PREMIUM")
    assert discover.news("NVDA").fallbackReason == "no_access"
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    found = discover.news("SPY")
    assert found.venue == "yahoo" and found.fallbackReason is None
    assert not sources.asked


@pytest.mark.parametrize(
    "body",
    [
        rss(extra=b'<!DOCTYPE x [<!ENTITY e "boom">]>'),
        b"<rss><channel><item>",
        b"x" * (discover.LARGEST + 1),
        httpx.ConnectError("down"),
    ],
)
def test_an_unreadable_yahoo_feed_is_unavailable_when_nothing_else_answers(
    sources, monkeypatch, body
):
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    sources.feed["body"] = body
    with pytest.raises(Unavailable):
        discover.news("NVDA")


def test_no_articles_is_an_empty_answer(sources, monkeypatch):
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    sources.feed["body"] = rss()
    found = discover.news("ZZZZ")
    assert found.venue == "yahoo" and found.results == []


@pytest.mark.parametrize("symbol", ["hl:BTC", "hl:xyz:NVDA", "NV DA", "../x"])
def test_news_refuses_testnet_markets(sources, symbol):
    with pytest.raises(Invalid):
        discover.news(symbol)
    assert not sources.asked and not sources.yahoo


def test_guests_reach_both_routes_and_openapi_lists_them():
    for path in ("market/symbols", "market/news"):
        assert main.RESEARCH.fullmatch(f"/api/v1/{path}")
    paths = main.app.openapi()["paths"]
    assert "/api/v1/market/symbols" in paths and "/api/v1/market/news" in paths


# Limits: a short limit backs off briefly, a daily one or a key refusal an hour.


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(av.time, "monotonic", lambda: now[0])
    return now


@pytest.mark.parametrize(
    "notice, seconds, reason",
    [
        (
            {"Note": "Our standard API rate limit is 75 requests per minute."},
            60,
            "limit",
        ),
        ({"Information": "Please limit to 1 request per second."}, 5, "limit"),
        (
            {"Note": "Our standard API rate limit is 25 requests per day."},
            3600,
            "limit",
        ),
        ({"Information": "Your API key is invalid."}, 3600, "no_access"),
    ],
)
def test_limits_pause_only_as_long_as_they_need(
    sources, clock, notice, seconds, reason
):
    sources.replies["SYMBOL_SEARCH"] = notice
    with pytest.raises(Unavailable):
        av.call("SYMBOL_SEARCH", keywords="a")
    clock[0] += seconds - 1
    with pytest.raises(Unavailable) as paused:
        av.call("SYMBOL_SEARCH", keywords="b")
    assert paused.value.reason == reason and len(sources.asked) == 1
    clock[0] += 1
    sources.replies["SYMBOL_SEARCH"] = SEARCH
    assert av.call("SYMBOL_SEARCH", keywords="c") == SEARCH


def test_a_429_backs_off_a_minute(sources, clock):
    sources.replies["SYMBOL_SEARCH"] = (429, {})
    with pytest.raises(Unavailable):
        av.call("SYMBOL_SEARCH", keywords="a")
    assert av._paused[0] == 1060


def test_calls_beyond_those_in_flight_wait_then_give_way(sources, monkeypatch):
    monkeypatch.setattr(av, "WAIT", 0.01)
    monkeypatch.setattr(av, "_flying", [av.CONCURRENT])
    with pytest.raises(Unavailable) as busy:
        av.call("SYMBOL_SEARCH", keywords="a")
    assert busy.value.reason == "limit" and not sources.asked and av._day[1] == 0


# Failures found in review: each is answered without a crash, a leak or a retry.


def test_concurrent_failures_ask_each_source_once(sources, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    sources.replies["NEWS_SENTIMENT"] = httpx.ReadTimeout("slow")
    sources.feed["body"] = httpx.ReadTimeout("slow")
    with ThreadPoolExecutor(5) as pool:
        outcomes = list(pool.map(lambda _: outcome("TSLA"), range(5)))
    assert outcomes == ["503"] * 5
    assert len(sources.asked) == 1 and sources.yahoo == ["TSLA"]


def outcome(symbol):
    try:
        discover.news(symbol)
    except Unavailable:
        return "503"
    return "200"


@pytest.mark.parametrize(
    "change",
    [
        {"url": "https://[foo/"},
        {"url": "https://news.example:bad/path"},
        {"url": "https://news.example:99999/x"},
        {"ticker_sentiment": True},
    ],
)
def test_malformed_articles_are_dropped_not_fatal(sources, change):
    sources.replies["NEWS_SENTIMENT"] = {"feed": [story("Odd", "NVDA") | change]}
    sources.feed["body"] = rss()
    found = discover.news("NVDA")
    assert found.results == [] and found.fallbackReason == "no_data"


def test_a_search_echoing_the_key_never_shows_it(sources):
    row = SEARCH["bestMatches"][0] | {"1. symbol": "DELL", "2. name": KEY}
    sources.replies["SYMBOL_SEARCH"] = {"bestMatches": [row]}
    found = discover.symbols("dell")
    assert KEY not in found.model_dump_json()
    assert found.results[0].name == "[hidden]"


def test_unreadable_yahoo_search_rows_are_skipped(monkeypatch):
    def get(url, params=None, headers=None, timeout=None):
        body = {"quotes": [None, "x", {"symbol": "NVDA", "quoteType": "EQUITY"}]}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    assert [m["symbol"] for m in market_data.search("nvidia")["matches"]] == ["NVDA"]


def test_a_feed_about_another_symbol_has_nothing(sources, monkeypatch):
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    story_row = (
        "MSFT story",
        "https://finance.example/m",
        dated(-timedelta(hours=1)),
        None,
    )
    body = rss(story_row).replace(
        b"<channel>",
        b"<channel><title>Yahoo! Finance: MSFT News</title>"
        b"<link>https://finance.yahoo.com/quote/MSFT/</link>",
    )
    sources.feed["body"] = body
    assert discover.news("BTC").results == []
    alpha_prices.reset()
    sources.feed["body"] = body.replace(b"MSFT", b"BTC-USD")
    assert [a.title for a in discover.news("BTC").results] == ["BTC-USD story"]


def test_a_bare_list_from_yahoo_search_is_no_match(monkeypatch):
    def get(url, params=None, headers=None, timeout=None):
        return httpx.Response(200, json=[], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    assert market_data.search("nvidia")["matches"] == []


def test_the_feed_link_names_its_symbol_in_the_query_too(sources, monkeypatch):
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    row = ("Story", "https://finance.example/s", dated(-timedelta(hours=1)), None)
    header = b"<channel><link>http://finance.yahoo.com/q/h?s=%s</link>"
    sources.feed["body"] = rss(row).replace(b"<channel>", header % b"MSFT")
    assert discover.news("BTC").results == []
    alpha_prices.reset()
    sources.feed["body"] = rss(row).replace(b"<channel>", header % b"BTC-USD")
    assert [a.title for a in discover.news("BTC").results] == ["Story"]


@pytest.mark.parametrize(
    "reply, empty",
    [
        ({"feed": []}, True),
        ({"feed": [story("Other ticker", "AMD")]}, True),
        ({"items": "0", "Information": "No articles found."}, True),
        ({"feed": "x"}, False),
        ({}, False),
        ({"feed": [], "message": "demo"}, False),
    ],
)
def test_alpha_news_with_nothing_stands_when_yahoo_fails(sources, reply, empty):
    sources.replies["NEWS_SENTIMENT"] = reply
    sources.feed["body"] = httpx.ReadTimeout("slow")
    if not empty:
        with pytest.raises(Unavailable):
            discover.news("NVDA")
        return
    found = discover.news("NVDA")
    assert (found.venue, found.source, found.fallbackReason, found.results) == (
        "alpha-vantage",
        "Alpha Vantage · NEWS_SENTIMENT",
        None,
        [],
    )


@pytest.mark.parametrize(
    "reply, empty",
    [
        ({"bestMatches": []}, True),
        ({"bestMatches": SEARCH["bestMatches"][1:]}, True),  # Only a coin-ticker fund.
        ({"bestMatches": "x"}, False),
        ({}, False),
        ((500, {}), False),
    ],
)
def test_alpha_search_with_nothing_stands_when_yahoo_fails(sources, reply, empty):
    sources.replies["SYMBOL_SEARCH"] = reply
    sources.feed["search"] = Unavailable("Yahoo Finance search unavailable")
    if not empty:
        with pytest.raises(Unavailable):
            discover.symbols("nothing")
        return
    found = discover.symbols("nothing")
    assert (found.venue, found.fallbackReason, found.results) == (
        "alpha-vantage",
        None,
        [],
    )
