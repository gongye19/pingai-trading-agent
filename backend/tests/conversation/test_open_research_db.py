"""The first model turn needs evidence even if the model requests no tools."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.automation import signals, sources
from app.market import market_data
from tests.support.http import stream
from tests.support.models import call, plan
from tests.support.streaming import streamed
from tests.support.workspace import model, op, post, prepare

VALUE = "我觉得anthropic被高估了"
WORRY = "我很担心这个月的市场"


@pytest.fixture
def feeds(monkeypatch):
    now = datetime.now(UTC)
    calls = []

    def news(query, source):
        calls.append((source, query.lower()))
        return [
            dict(
                title=f"{query} {label}",
                date=(now - timedelta(days=age)).isoformat() if age else None,
                url=f"https://example.invalid/{label}",
            )
            for label, age in [
                ("outdated-471", 60),
                ("earlier-256", 7),
                ("undated-938", None),
                ("recent-382", 1),
            ]
        ]

    def search(query):
        calls.append(("search", query.lower()))
        return dict(query=query, source="Yahoo Finance search", matches=[])

    def series(symbol, source="yahoo", missing="fail"):
        calls.append(("series", symbol))
        bars = []
        for n in range(35, 0, -1):
            price = Decimal(5000 - n)
            day = now.date() - timedelta(days=n)
            bars.append(market_data.Bar(day, price, price, price, price))
        return market_data.Series(symbol, "Yahoo Finance", "UTC", False, bars, [])

    def yields():
        calls.append(("yields", "US"))
        return dict(
            source="US Treasury · daily par yield curve",
            date=(now.date() - timedelta(days=1)).isoformat(),
            yields={"10y": 4.31, "2y": 3.95},
        )

    monkeypatch.setattr(signals, "headlines", news)
    monkeypatch.setattr(market_data, "search", search)
    monkeypatch.setattr(market_data, "series", series)
    monkeypatch.setattr(sources, "treasury_yields", yields)
    monkeypatch.setattr(sources, "treg", lambda *a, **kw: pytest.fail("paid source"))
    return calls


def ask(client, monkeypatch, question, ndjson):
    body = dict(session_id="research", question=question)
    answer = "先核对证据。没有数据不能下定论。"
    seen = model(monkeypatch, answer)
    if ndjson:
        seen = streamed(monkeypatch, [answer[:7], answer[7:]])
        *events, done = stream(client, "chat", **body)
        assert done["type"] == "done"
        assert "".join(e["text"] for e in events if e["type"] == "delta") == answer
        assert all(e["type"] != "error" for e in events)
        reply = done["reply"]
    else:
        reply = post(client, "chat", **body)
    assert len(seen) == 1 and reply["answer"] == answer
    assert not reply["actions"] and not reply["approval"]
    prompt = json.loads(seen[0][0].parts[0].content)
    assert prompt["question"] == question
    return prompt["context"].get("research"), reply["sources"]


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize(
    "question,kind",
    [(VALUE, "valuation"), (WORRY, "market")],
    ids=["company", "market"],
)
def test_evidence_precedes_direct_answer(
    clients, monkeypatch, feeds, question, kind, ndjson
):
    research, labels = ask(clients[0], monkeypatch, question, ndjson)
    assert research and research["kind"] == kind
    assert datetime.fromisoformat(research["asOf"]).utcoffset() == timedelta(0)
    data = json.dumps(research["items"])
    assert "outdated-471" not in data and "undated-938" not in data
    assert data.index("recent-382") < data.index("earlier-256")
    assert labels and set(labels) == {
        item["source"] for item in research["items"] if "error" not in item
    }
    if kind == "valuation":
        assert research["subject"].lower() == "anthropic"
        assert {
            (s, "anthropic") for s in ("search", "Yahoo Finance", "Hacker News")
        } <= set(feeds)
    else:
        assert {s for k, s in feeds if k == "series"} >= {"^GSPC", "^IXIC", "^VIX"}
        assert ("yields", "US") in feeds and "4.31" in data
        assert ("Yahoo Finance", "stock market") in feeds


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
def test_failed_sources_are_not_cited(clients, monkeypatch, feeds, ndjson):
    def offline(*args, **kwargs):
        raise TimeoutError("private-upstream-diagnostic-816")

    monkeypatch.setattr(signals, "headlines", offline)
    monkeypatch.setattr(market_data, "search", offline)
    research, labels = ask(clients[0], monkeypatch, VALUE, ndjson)
    assert research and research["status"] == "unavailable"
    assert not labels and research["items"]
    assert all(item.get("error") for item in research["items"])
    assert "private-upstream-diagnostic-816" not in str(research)


def test_one_missing_feed_keeps_other_evidence(clients, monkeypatch, feeds):
    def missing():
        raise TimeoutError()

    monkeypatch.setattr(sources, "treasury_yields", missing)
    research, labels = ask(clients[0], monkeypatch, WORRY, True)
    assert research and research["status"] == "partial"
    assert "recent-382" in str(research) and labels
    assert all("Treasury" not in label for label in labels)


@pytest.mark.parametrize("question", ["不要联网，" + VALUE, "离线讨论，" + WORRY])
def test_explicit_offline_request_skips_research(clients, monkeypatch, feeds, question):
    research, labels = ask(clients[0], monkeypatch, question, False)
    assert not research and not labels and not feeds


@pytest.mark.parametrize(
    "attempt",
    [
        prepare(kind="task", query="Anthropic", source="Hacker News", interval=3600),
        call("propose_strategy", plan=plan().model_dump()),
        call(
            "validate_idea",
            idea=dict(
                title="Market",
                hypothesis="Is ETH rising?",
                symbols=["ETH"],
                days=30,
                method="Compare first and last closes.",
            ),
        ),
    ],
    ids=["task", "backtest", "idea"],
)
def test_concern_is_not_permission_to_start_work(clients, monkeypatch, feeds, attempt):
    a, _ = clients
    seen = model(monkeypatch, attempt, "只做分析。")
    reply = post(a, "chat", question=WORRY, session_id="market")
    assert not reply["approval"] and not reply["actions"]
    state = op(a)
    assert not state["items"] and not state["trades"]
    # Research is offered nothing that writes, so the attempt cannot run.
    assert not {"prepare_action", "propose_strategy", "validate_idea"} & seen.offered[0]
