"""Schema mistakes must not present a provider interruption or create an idea."""

import json

import pytest

from app.conversation import agent
from tests.support.http import stream
from tests.support.models import call, returns
from tests.support.readings import from_idea, read
from tests.support.streaming import streamed, tool
from tests.support.workspace import model, op, post

QUESTION = "选过去14天，比较 BTC 和 ETH 对应期间的涨幅，请现在开始验证这个想法。"
REQUEST = dict(
    question=QUESTION,
    session_id="comparison",
    prior_questions=["验证一下 BTC 的涨幅是否跑赢 ETH。"],
)
IDEA = dict(
    title="BTC vs ETH",
    hypothesis="BTC outperformed ETH",
    symbols=["BTC", "ETH"],
    days=14,
    method="Compare percentage gains over the chosen period.",
)
VALID = dict(idea=IDEA)
MISSING = dict(idea={k: v for k, v in IDEA.items() if k != "method"})


@pytest.fixture(autouse=True)
def stated(monkeypatch):
    """Each request states the idea's symbols and period."""
    read(monkeypatch, *[from_idea(QUESTION, IDEA)] * 3)


@pytest.mark.parametrize(
    "args",
    [
        MISSING,
        IDEA,
        VALID | {"idea": IDEA | {"symbols": "BTC,ETH"}},
        VALID | {"idea": json.dumps(IDEA | {"unknown": 1})},
        VALID | {"idea": json.dumps(json.dumps(IDEA))},
        VALID | {"idea": '{"days":14'},
        VALID | {"idea": " " * 16_384 + json.dumps(IDEA)},
    ],
    ids=[
        "missing",
        "flat",
        "bad-symbols",
        "extra-key",
        "double-encoded",
        "truncated",
        "over-limit",
    ],
)
def test_invalid_idea_ends_stream_without_scheduling(clients, monkeypatch, args):
    client, other = clients
    monkeypatch.setattr(agent, "config", lambda: ("test", "fixture", ""))
    seen = streamed(monkeypatch, [tool("validate_idea", **args)])
    *progress, done = stream(client, "chat", **REQUEST)
    assert done["type"] == "done" and len(seen) == 2
    assert [e["status"] for e in progress if "step" in e] == [
        "start",
        "failed",
        "start",
        "failed",
    ]
    reply = done["reply"]
    assert "未启动" in reply["answer"] and "验证" in reply["answer"]
    assert not reply["approval"] and not reply["actions"]
    assert not op(client)["items"] and not op(other)["items"]


def test_single_corrected_call_starts_only_the_chosen_window(clients, monkeypatch):
    client, _ = clients
    seen = model(
        monkeypatch,
        call("validate_idea", **MISSING),
        call("validate_idea", **VALID),
        "已启动。",
    )
    reply = post(client, "chat", **REQUEST)
    (item,) = op(client)["items"]
    assert len(seen) == 3 and item["spec"] == IDEA
    assert [card["id"] for card in reply["actions"]] == [item["id"]]


def test_previous_success_is_not_denied_or_repeated(clients, monkeypatch):
    client, _ = clients
    seen = model(
        monkeypatch, call("validate_idea", **VALID), call("validate_idea", **MISSING)
    )
    reply = post(client, "chat", **REQUEST)
    (item,) = op(client)["items"]
    assert len(seen) == 3 and "卡片" in reply["answer"]
    assert [card["id"] for card in reply["actions"]] == [item["id"]]


def test_json_encoded_idea_uses_normal_validation_and_deduplication(
    clients, monkeypatch
):
    client, other = clients
    monkeypatch.setattr(agent, "config", lambda: ("test", "fixture", ""))
    args = dict(idea=json.dumps(IDEA))
    for _ in range(2):
        seen = streamed(monkeypatch, [tool("validate_idea", **args)], ["已启动。"])
        *events, done = stream(client, "chat", **REQUEST)
        assert len(seen) == 2 and done["type"] == "done"
        assert [e["status"] for e in events if "step" in e] == ["start", "done"]
        (item,) = op(client)["items"]
        assert item["spec"] == IDEA
        assert [a["id"] for a in done["reply"]["actions"]] == [item["id"]]
        assert not done["reply"]["approval"]
    assert not op(other)["items"]


def test_json_encoded_idea_cannot_change_selected_days(clients, monkeypatch):
    client, _ = clients
    args = dict(idea=json.dumps(IDEA | {"days": 90}))
    seen = model(monkeypatch, call("validate_idea", **args), "请确认验证时段。")
    reply = post(client, "chat", **REQUEST)
    assert returns(seen)[0]["error"] == "clarification_required"
    assert not reply["actions"] and not op(client)["items"]
