"""Replay GLM's string-valued idea inside otherwise normal tool arguments."""

import json

import pytest
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from app.conversation import agent
from tests.support.http import stream
from tests.support.models import returns
from tests.support.readings import read, stated
from tests.support.streaming import streamed, tool
from tests.support.workspace import op, post

QUESTION = "验证一下 BTC 的涨幅是否跑赢 ETH。"
CHOICE = "选过去14天，比较 BTC 和 ETH 对应期间的涨幅，请现在开始验证这个想法。"
IDEA = dict(
    title="BTC vs ETH",
    hypothesis=QUESTION,
    symbols=["BTC", "ETH"],
    days=14,
    method="比较两者在同一区间内的涨幅。",
)
ENCODED = json.dumps(IDEA, ensure_ascii=False)


@pytest.fixture
def conversation(clients, monkeypatch):
    a, _ = clients
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "configured", ""))
    symbols, claim = ["BTC", "ETH"], dict(text=QUESTION)
    read(monkeypatch, stated(QUESTION, "idea", symbols=symbols, hypothesis=claim))
    streamed(monkeypatch, ["要验证多长时间？默认近30天。"])
    done = stream(a, "chat", session_id="compare", question=QUESTION)[-1]
    assert done["type"] == "done"
    reply = done["reply"]
    assert not reply["actions"] and not op(a)["items"]
    turn = dict(question=QUESTION, answer=reply["answer"], model=reply["model"])
    chat = dict(id="compare", title="BTC", scope=dict(entry="workspace"), turns=[turn])
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    return a


def choose(client, monkeypatch, idea, quote="过去14天"):
    """The user picks the period; the reading quotes it (or misquotes it)."""
    seen = []
    days = int("".join(c for c in quote if c.isdigit()))
    window = dict(days=days, quote=quote)
    read(monkeypatch, dict(act="update", task="idea", terms=dict(window=window)))

    async def respond(messages, info):
        retry = any(
            isinstance(p, ToolReturnPart) and p.outcome == "retried"
            for p in messages[-1].parts
        )
        seen.append(messages)
        # GLM sent the same nested string even after a validation retry.
        if len(seen) == 1 or (retry and len(seen) == 2):
            yield tool("validate_idea", idea=idea)
        else:
            yield "收到。"

    model = FunctionModel(stream_function=respond)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model))
    events = stream(client, "chat", session_id="compare", question=CHOICE)
    prompt = json.loads(seen[0][0].parts[0].content)
    assert prompt["question"] == CHOICE and prompt["history"][-1][0] == QUESTION
    assert events[-1]["type"] == "done", events
    assert all(e["type"] != "error" for e in events)
    reply = events[-1]["reply"]
    assert not reply["approval"]
    return reply["actions"], events, returns(seen)


@pytest.mark.parametrize("idea", [IDEA, ENCODED], ids=["object", "json-string"])
def test_selected_window_starts_once(conversation, monkeypatch, idea):
    actions, events, results = choose(conversation, monkeypatch, idea)
    assert [e["status"] for e in events if e.get("action") == "start_idea_check"] == [
        "start",
        "done",
    ]
    (card,) = actions
    (item,) = op(conversation)["items"]
    assert item["id"] == card["id"] == results[-1]["id"]
    assert item["session_id"] == "compare" and item["state"] == "active"
    assert item["kind"] == "idea" and item["spec"] == card["spec"] == IDEA


@pytest.mark.parametrize("quote", ["过去14天", "过去90天"])
def test_string_idea_still_requires_selected_window(conversation, monkeypatch, quote):
    stale = json.dumps(IDEA | {"days": 90})
    actions, _, results = choose(conversation, monkeypatch, stale, quote)
    assert not actions and not op(conversation)["items"]
    assert (
        isinstance(results[-1], dict)
        and results[-1].get("error") == "clarification_required"
    )


@pytest.mark.parametrize(
    "idea",
    [
        json.dumps(ENCODED),
        ENCODED[:-1],
        json.dumps([IDEA]),
        json.dumps(IDEA | {"symbols": []}),
        json.dumps(IDEA | {"unexpected": True}),
        json.dumps(IDEA | {"days": 0}),
    ],
    ids=["double-encoded", "truncated", "array", "empty-symbols", "extra", "zero-days"],
)
def test_invalid_idea_never_creates_a_check(conversation, monkeypatch, idea):
    actions, events, _ = choose(conversation, monkeypatch, idea)
    assert events[-1]["reply"]["answer"].strip()
    assert not actions and not op(conversation)["items"]
