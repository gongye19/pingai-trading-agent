"""Evidence is fetched from free sources, dated, and never invents a listing."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.automation import signals, sources
from app.conversation import evidence, tools
from app.market import market_data


@pytest.mark.parametrize(
    "question,found",
    [
        ("我觉得anthropic被高估了", ("valuation", "anthropic")),
        ("I think Anthropic is overvalued", ("valuation", "Anthropic")),
        ("英伟达被高估了吗", ("valuation", "英伟达")),
        ("我很担心这个月的市场", ("market", None)),
        ("I'm worried about the market this month", ("market", None)),
        ("我觉得英伟达估值太高，帮我做空", None),
        ("不要联网，我觉得anthropic被高估了", None),
        ("为什么我的策略没买", None),
    ],
)
def test_topic(question, found):
    assert evidence.topic(question) == found


def bars(closes, end):
    return [
        market_data.Bar(day, Decimal(c), Decimal(c), Decimal(c), Decimal(c))
        for day, c in zip(
            [end - timedelta(days=len(closes) - 1 - i) for i in range(len(closes))],
            closes,
            strict=True,
        )
    ]


def test_month_change_uses_the_previous_month_close(monkeypatch):
    today = datetime.now(UTC).date()
    start = today.replace(day=1)
    data = bars([100, 110], start - timedelta(days=1))
    if today > start:
        data += bars([121], today - timedelta(days=1))
    series = market_data.Series("^GSPC", "Yahoo Finance", "UTC", False, data, [])
    monkeypatch.setattr(market_data, "series", lambda *a: series)
    move = evidence.move("^GSPC")
    if today > start:
        assert move["window"] == "month-to-date" and move["changePct"] == "10.00"
        assert move["startClose"] == "110"
    else:
        assert move["window"] == "last 30 days"


NOW = datetime.now(UTC)


def label(**ago):
    return f"Yahoo Finance · {NOW - timedelta(**ago):%Y-%m-%d %H:%M} UTC"


@pytest.mark.parametrize(
    "question,name",
    [
        ("我觉得英伟达估值太高", "英伟达"),
        ("帮我分析一下宁德时代的估值", "宁德时代"),
        ("我老婆觉得英伟达的股票太贵了", "英伟达"),
        ("我手里的英伟达是不是被高估了", "英伟达"),
        ("市场是不是低估了比亚迪的潜力", "比亚迪"),
        ("anthropic你觉得高估了吗", "anthropic"),
        ("anthropic这家公司，我觉得被高估了", "anthropic"),
        ("我在Google上班，我觉得anthropic被高估了", "anthropic"),
        ("Is Nvidia's valuation too high?", "Nvidia"),
        ("Is Anthropic overvalued given its latest funding round?", "Anthropic"),
        ("How overvalued is Berkshire Hathaway?", "Berkshire Hathaway"),
        ("My boss John thinks Tesla is overvalued", "Tesla"),
    ],
)
def test_only_the_named_subject_is_searched(question, name):
    assert evidence.topic(question) == ("valuation", name)


@pytest.mark.parametrize(
    "question",
    [
        "我的抑郁症药太贵了",
        "我老婆的工资被低估了",
        "上个月花五十万给儿子买的那套学区房太贵了",
        "去年底跟老王一起在城东投资开的那家火锅店估值太高",
        "我上周刚离婚，现在是不是太贵了",
        "估值是不是太高了",
        "我在Google上班，感觉被低估了",
        "someone@example.com 被高估了",
        "13800001111 被高估了",
        "My salary is undervalued",
        "the small bakery near home that cousin Lee opened last spring overvalued",
    ],
)
def test_personal_or_unclear_text_is_never_sent(question):
    assert evidence.topic(question) is None


def test_headlines_need_a_title_and_a_past_recent_date():
    def row(title, **ago):
        return dict(title=title, date=(NOW - timedelta(**ago)).isoformat(), url="u")

    rows = [
        row("older", days=9),
        row("future", minutes=-5),
        row("stale", days=46),
        row(" ", days=1),
        row(None, days=1),
        dict(date=NOW.isoformat()),
        dict(title="undated", date=None),
        row("newer", days=1),
    ]
    assert [r["title"] for r in evidence.recent(rows, NOW)] == ["newer", "older"]


@pytest.fixture
def company(monkeypatch):
    """Two good headlines; the test chooses the ticker matches and quote."""

    def run(matches, quote=None):
        rows = [dict(title="Round", date=(NOW - timedelta(days=1)).isoformat())]
        monkeypatch.setattr(signals, "headlines", lambda q, s: rows)
        monkeypatch.setattr(
            market_data, "search", lambda q: dict(source="search", matches=matches)
        )
        monkeypatch.setattr(market_data, "latest", lambda s: ("471.25", quote))
        return evidence.gather(("valuation", "anthropic"), "")

    return run


EQUITY = dict(symbol="ANT", name="Anthropic, PBC", type="EQUITY")


@pytest.mark.parametrize(
    "matches",
    [
        [],
        [dict(symbol="ANTX", name="Anthropic Futures", type="FUTURE")],
        [dict(symbol="OTH", name="Other Inc", type="EQUITY")],
    ],
    ids=["empty", "futures", "other-company"],
)
def test_no_matching_stock_is_unknown_but_news_stays(company, matches):
    report = company(matches, label(days=1))
    *news, stock = report["items"]
    assert report["status"] == "partial" and "471.25" not in str(report)
    assert stock["note"] and "quote" not in stock
    assert all(i["results"] and "note" not in i for i in news)


@pytest.mark.parametrize(
    "quote",
    [
        label(days=5, minutes=2),
        label(minutes=-10),
        "Yahoo Finance",
        "Yahoo Finance · 2026-99-99 21:00 UTC",
        None,
    ],
    ids=["outdated", "future", "undated", "invalid", "missing"],
)
def test_quote_without_a_current_date_is_unknown(company, quote):
    report = company([EQUITY], quote)
    stock = report["items"][-1]
    assert report["status"] == "partial" and "471.25" not in str(report)
    assert stock["note"] and stock["quote"]["error"]


def test_quote_from_a_long_weekend_is_current(company):
    report = company([EQUITY], label(days=4, hours=23))
    assert report["status"] == "ok"
    assert report["items"][-1]["quote"]["price"] == "471.25"


def test_only_a_name_matched_equity_is_priced(monkeypatch):
    matches = [
        dict(symbol="ANTX", name="Anthropic Futures", type="FUTURE"),
        dict(symbol="ANT", name="Anthropic, PBC", type="EQUITY"),
    ]
    monkeypatch.setattr(
        market_data,
        "search",
        lambda q: dict(source="Yahoo Finance search", matches=matches),
    )
    priced = []

    def latest(symbol):
        priced.append(symbol)
        return "100", label(days=1)

    monkeypatch.setattr(market_data, "latest", latest)
    item = evidence.listing("anthropic", NOW)
    assert priced == ["ANT"] and item["quote"]["symbol"] == "ANT"
    assert [m["nameMatches"] for m in item["matches"]] == [True, True]


def test_an_alpha_vantage_match_is_priced_by_alpha_vantage(monkeypatch):
    match = dict(symbol="NVDA", name="NVIDIA Corp", type="Equity")
    monkeypatch.setattr(
        tools,
        "search_symbols",
        lambda q: dict(
            source="Alpha Vantage · SYMBOL_SEARCH",
            venue="alpha-vantage",
            matches=[match],
        ),
    )
    close = dict(
        symbol="NVDA",
        price="131",
        source="Alpha Vantage · GLOBAL_QUOTE close 2026-12-23",
        venue="alpha-vantage",
        priceType="close",
        tradingDay="2026-12-23",
    )
    monkeypatch.setattr(tools, "quote", lambda s: close)
    monkeypatch.setattr(market_data, "latest", lambda s: pytest.fail("Yahoo price"))
    item = evidence.listing("nvidia", NOW)
    assert item["venue"] == "alpha-vantage" and item["quote"] == close


def test_a_yahoo_match_is_priced_only_by_yahoo(monkeypatch):
    match = dict(symbol="NVDA", name="NVIDIA Corp", type="EQUITY")
    monkeypatch.setattr(
        tools,
        "search_symbols",
        lambda q: dict(
            source="Yahoo Finance search",
            venue="yahoo",
            fallbackReason="unavailable",
            matches=[match],
        ),
    )
    # A slow or refused Alpha Vantage is not asked again for the price.
    monkeypatch.setattr(tools, "quote", lambda s: pytest.fail("Alpha Vantage again"))
    monkeypatch.setattr(market_data, "latest", lambda s: ("100", label(days=1)))
    item = evidence.listing("nvidia", NOW)
    assert item["fallbackReason"] == "unavailable"
    assert item["quote"] == dict(
        symbol="NVDA",
        price="100",
        source=label(days=1),
        venue="yahoo",
        priceType="latest",
    )


def test_failures_are_unknown_and_redacted(monkeypatch):
    def down(*args):
        raise TimeoutError("secret-upstream-detail")

    monkeypatch.setattr(signals, "headlines", down)
    monkeypatch.setattr(market_data, "search", down)
    report = evidence.gather(("valuation", "anthropic"), "我觉得anthropic被高估了")
    assert report["status"] == "unavailable" and report["subject"] == "anthropic"
    assert all(i["error"] == "unavailable" for i in report["items"])
    assert "secret" not in str(report)


def test_crypto_worry_adds_sentiment(monkeypatch):
    called = []
    monkeypatch.setattr(market_data, "series", lambda *a: called.append("s") or 1 / 0)
    monkeypatch.setattr(sources, "treasury_yields", lambda: {"source": "UST"})
    monkeypatch.setattr(signals, "headlines", lambda q, s: [])
    monkeypatch.setattr(
        sources, "crypto_sentiment", lambda days: {"source": "Fear & Greed"}
    )
    report = evidence.gather(("market", None), "我很担心这个月的币圈行情")
    labels = [i["source"] for i in report["items"]]
    assert "Fear & Greed" in labels and report["status"] == "partial"
