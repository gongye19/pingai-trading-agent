"""The intent check: one short model call before a card, failing closed."""

import asyncio
import json

import httpx
import pytest

from app.conversation import agent
from app.conversation.intent import judge  # The real one, before the conftest stand-in.

PROPOSAL = {"kind": "order", "symbol": "ETH", "side": "buy", "usd": "20"}


@pytest.fixture
def glm(monkeypatch):
    """The real GLM client against a fixture transport; returns the bodies sent."""
    sent, replies = [], []

    def respond(request):
        sent.append(json.loads(request.content))
        reply, finish = replies.pop(0), "stop"
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, tuple):
            reply, finish = reply
        message = dict(role="assistant", content=reply)
        choice = dict(index=0, message=message, finish_reason=finish)
        body = dict(id="1", object="chat.completion", created=1, choices=[choice])
        return httpx.Response(200, json=body | {"model": "glm-5.4"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    real = agent.glm
    monkeypatch.setattr(agent, "config", lambda: ("glm-5.4", "fixture", "https://g"))
    monkeypatch.setattr(agent, "glm", lambda *a: real(*a, client))
    return sent, replies


def ask(question="现在买入20美元ETH", earlier=("a", "b", "c")):
    return asyncio.run(judge(question, earlier, PROPOSAL))


@pytest.mark.parametrize(
    "reply,expected",
    [
        ("true", True),
        ("True.", True),
        ("false", False),
        ("yes", False),
        ("", False),
        ("...true...", False),
        ("true or false", False),
        (("true", "length"), False),
        (("true", "content_filter"), False),
        (("true", "tool_calls"), False),
    ],
)
def test_only_a_plain_true_allows(glm, reply, expected):
    sent, replies = glm
    replies.append(reply)
    assert ask() is expected
    (body,) = sent
    assert body["thinking"] == {"type": "disabled"} and not body.get("tools")
    words = json.loads(body["messages"][-1]["content"])
    # The latest message, the two before it and the proposal; nothing else.
    assert words == {
        "latest": "现在买入20美元ETH",
        "earlier": ["b", "c"],
        "proposal": PROPOSAL,
    }


def test_failures_and_missing_key_are_no(glm, monkeypatch):
    sent, replies = glm
    replies.append(httpx.ConnectError("down"))
    assert ask() is False
    monkeypatch.setattr(agent, "config", lambda: ("glm-5.4", "", ""))
    assert ask() is False and len(sent) == 1


def test_timeout_is_no(glm, monkeypatch):
    from app.conversation import intent

    sent, replies = glm
    replies.append("true")
    monkeypatch.setattr(intent, "SECONDS", 0)
    assert ask() is False


def test_check_tells_an_order_alert_from_a_reminder():
    from app.conversation import intent

    words = " ".join(intent.CHECK.split())
    for phrase in (
        "An alert with a side buys or sells automatically when it triggers.",
        "A request only to be notified or reminded is false for an alert with a side.",
        "An alert without a side only notifies: it is false when the user asked to "
        "buy or sell when it triggers.",
        "A symbol, side, amount, price or direction different from what the user "
        "asked is false.",
        "When unsure, reply false.",
    ):
        assert phrase in words


def test_standard_54_judge_has_room_to_think_but_still_fails_closed(glm, monkeypatch):
    sent, replies = glm
    monkeypatch.setattr(
        agent,
        "config",
        lambda: ("glm-5.4", "fixture", "https://open.bigmodel.cn/api/paas/v4"),
    )
    replies.append(("true", "length"))
    assert not ask()
    (body,) = sent
    assert body["thinking"] == {"type": "enabled"}
    assert body["reasoning_effort"] == "low" and not body.get("tools")
    assert body.get("max_completion_tokens", body.get("max_tokens")) == 512
