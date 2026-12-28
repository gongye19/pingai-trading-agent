"""Evidence fetched before the model streams as steps, like the model's own reads."""

import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.automation import signals, sources
from app.conversation import evidence
from app.market import market_data
from tests.support.http import stream
from tests.support.streaming import streamed
from tests.support.workspace import model, post

VALUE = "我觉得anthropic被高估了"
WORRY = "我很担心这个月的市场"
ANSWER = "先核对证据。"


@pytest.fixture
def feeds(monkeypatch):
    now = datetime.now(UTC)

    def news(query, source):
        day = (now - timedelta(days=1)).isoformat()
        return [dict(title=f"{query} recent", date=day, url="https://example.invalid")]

    def search(query):
        match = dict(symbol="ANT", name="Anthropic, PBC", type="EQUITY")
        return dict(query=query, source="Yahoo Finance search", matches=[match])

    def series(symbol, source="yahoo", missing="fail"):
        bars = [
            market_data.Bar(now.date() - timedelta(days=n), *[Decimal(100 + n)] * 4)
            for n in range(35, 0, -1)
        ]
        return market_data.Series(symbol, "Yahoo Finance", "UTC", False, bars, [])

    def yields():
        day = (now.date() - timedelta(days=1)).isoformat()
        return dict(source="US Treasury", date=day, yields={"10y": 4.31})

    monkeypatch.setattr(signals, "headlines", news)
    monkeypatch.setattr(market_data, "search", search)
    monkeypatch.setattr(market_data, "series", series)
    monkeypatch.setattr(market_data, "latest", lambda s: (Decimal("312.4"), "Yahoo"))
    monkeypatch.setattr(sources, "treasury_yields", yields)
    monkeypatch.setattr(sources, "treg", lambda *a, **kw: pytest.fail("paid source"))


def steps(client, monkeypatch, question):
    model(monkeypatch, ANSWER)  # Configures the stand-in; streamed replaces it.
    streamed(monkeypatch, [ANSWER])
    *events, done = stream(client, "chat", session_id="research", question=question)
    assert done["type"] == "done" and done["reply"]["answer"] == ANSWER
    lines = [e for e in events if e["type"] == "progress" and "step" in e]
    first_text = next(i for i, e in enumerate(events) if e["type"] == "delta")
    started = {e["step"]: e for e in lines if e["status"] == "start"}
    ended = {e["step"]: e for e in lines if e["status"] != "start"}
    # Each source starts once and ends once, before the model writes.
    assert set(started) == set(ended) and len(lines) == 2 * len(started)
    assert all(events.index(e) < first_text for e in lines)
    return started, ended, events


def test_valuation_sources_stream_without_the_subject(clients, monkeypatch, feeds):
    started, ended, events = steps(clients[0], monkeypatch, VALUE)
    actions = sorted(e["action"] for e in started.values())
    assert actions == ["read_news", "read_news", "search_tickers"]
    assert all(e["status"] == "done" for e in ended.values())
    found = next(e for e in ended.values() if e["action"] == "search_tickers")
    # Like a chat search, the step names the venue that answered.
    assert found["detail"] == {"matches": ["ANT"], "count": 1, "venue": "yahoo"}
    assert all(e["detail"] == {"count": 1} for e in ended.values() if e is not found)
    progress = [e for e in events if e["type"] == "progress"]
    assert "anthropic" not in str(progress).lower()


def test_market_sources_name_only_index_symbols(clients, monkeypatch, feeds):
    started, ended, _ = steps(clients[0], monkeypatch, WORRY)
    shown = sorted((e["action"], e.get("symbol")) for e in started.values())
    assert shown == [
        ("read_news", None),
        ("read_price_history", "^GSPC"),
        ("read_price_history", "^IXIC"),
        ("read_price_history", "^VIX"),
        ("read_yields", None),
    ]
    assert all(e["status"] == "done" for e in ended.values())


def test_failed_and_slow_sources_end_as_failed(clients, monkeypatch, feeds):
    def offline(*args):
        raise TimeoutError("private-upstream-diagnostic")

    def slow(query):
        time.sleep(0.5)
        return {"matches": []}

    monkeypatch.setattr(signals, "headlines", offline)
    monkeypatch.setattr(market_data, "search", slow)
    monkeypatch.setattr(evidence, "SECONDS", 0.1)
    started, ended, events = steps(clients[0], monkeypatch, VALUE)
    assert len(started) == 3
    assert all(e["status"] == "failed" and "detail" not in e for e in ended.values())
    assert "private-upstream-diagnostic" not in str(events)


def test_json_reply_has_the_same_evidence(clients, monkeypatch, feeds):
    seen = model(monkeypatch, ANSWER)
    reply = post(clients[0], "chat", session_id="research", question=VALUE)
    assert len(seen) == 1 and reply["answer"] == ANSWER
    assert set(reply["sources"]) == {
        "Yahoo Finance · headlines",
        "Hacker News · headlines",
        "Yahoo Finance search",
    }
