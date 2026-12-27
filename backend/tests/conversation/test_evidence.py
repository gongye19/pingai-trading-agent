"""Evidence is fetched from free sources, dated, and never invents a listing."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.automation import signals, sources
from app.conversation import evidence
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
        return "100", "Yahoo Finance · 2026-12-24 21:00 UTC"

    monkeypatch.setattr(market_data, "latest", latest)
    item = evidence.listing("anthropic")
    assert priced == ["ANT"] and item["quote"]["symbol"] == "ANT"
    assert [m["nameMatches"] for m in item["matches"]] == [True, True]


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
