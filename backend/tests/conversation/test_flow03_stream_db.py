"""FLOW-03. Verify visible chat output and Testnet state on isolated workspaces."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.function import FunctionModel

from app.conversation import agent, intent
from app.main import app
from tests.support.http import stream
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post

ORDER = dict(kind="order", symbol="ETH", side="buy", usd=20)


def checked_reply(events):
    *updates, done = events
    assert done["type"] == "done"
    assert all(row["type"] in {"progress", "delta"} for row in updates)
    visible = "".join(row["text"] for row in updates if row["type"] == "delta")
    reply = done["reply"]
    assert visible == reply["answer"]
    return reply


@pytest.mark.parametrize(
    "question,prefix,live",
    [
        ("你好，简单介绍一下自己。", ["[[", "ans", "wer]]", "\n"], True),
        ("Explain diversification in plain English.", ["[[answer]]\n"], True),
        ("什么是波动率？", [], False),
        ("为什么这样建议？", [], True),
    ],
    ids=["split", "single", "unmarked", "explanation"],
)
def test_first_text_at_asgi_boundary(clients, monkeypatch, question, prefix, live):
    # TestClient buffers the response. Observe ASGI frames while the model waits
    # for the browser-facing stream, without comparing machine-specific timings.
    arrived = asyncio.Event()
    early = []
    first = "A portfolio can contain several different assets."
    last = " Their risks can differ."

    async def chunks(messages, info):
        for piece in prefix:
            yield piece
        yield first
        try:
            await asyncio.wait_for(arrived.wait(), timeout=1 if live else 0.1)
        except TimeoutError:
            pass
        early.append(arrived.is_set())
        yield last

    async def observed(scope, receive, send):
        async def capture(event):
            await send(event)
            if scope.get("path") == P + "chat":
                for line in event.get("body", b"").splitlines():
                    frame = json.loads(line)
                    if frame.get("type") == "delta" and frame["text"].strip():
                        arrived.set()

        await app(scope, receive, capture)

    model(monkeypatch, "unused")
    fake = FunctionModel(stream_function=chunks)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(fake))
    with TestClient(observed, headers={"x-pingai": "workspace"}) as client:
        post(client, "identity")
        result = checked_reply(
            stream(client, "chat", question=question, session_id="timing")
        )
    assert result["answer"] == first + last and not result["approval"]
    assert early == [live]


@pytest.mark.parametrize("allow", [True, False])
@pytest.mark.parametrize("words", [["已", "执", "行。"], ["Order ", "fill", "ed."]])
def test_late_tool_never_announces_execution(
    clients, signed_exchange, monkeypatch, allow, words
):
    a, b = clients
    sent = signed_exchange[-1]

    async def judge(*args, **kwargs):
        return allow

    monkeypatch.setattr(intent, "judge", judge)
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        [*words, tool("prepare_action", action=ORDER)],
        ["已经下单。"],
    )
    events = stream(a, "chat", question="Buy $20 of ETH", session_id="review")
    reply = checked_reply(events)
    assert not sent and not op(b)["trades"]
    if allow:
        assert reply["answer"] == agent.WAITING
        (trade,) = op(a)["trades"]
        assert trade["state"] == "review" and trade["id"] == reply["approval"]["id"]
    else:
        assert not reply["actions"] and not reply["approval"] and not op(a)["trades"]
        assert (
            "已经下单" not in reply["answer"] and "".join(words) not in reply["answer"]
        )


def test_read_only_address_is_per_owner_and_disconnect_clears_it(clients, exchange):
    a, b = clients
    address, _, _, sent = exchange

    def check(client, expected):
        data = op(client)
        assert data["address"] == expected
        assert not data["signing"] and data["agentId"] is None
        state = client.get(P + "wallet/agent").json()
        assert state["address"] == expected and state["state"] == "disabled"
        assert not state["manual"] and state["id"] is None
        if not expected:
            assert client.get(P + "account").status_code == 409

    check(a, None)
    post(a, "wallet", address=address)
    check(a, address)
    check(b, None)
    post(a, "wallet", address=None)
    check(a, None)
    assert not sent


@pytest.mark.parametrize(
    "action",
    [
        tool("prepare_action", action=ORDER),
        tool(
            "prepare_action",
            action=dict(kind="alert", symbol="ETH", direction="below", threshold=1800),
        ),
        tool(
            "ask_details",
            intent="conditional_order",
            symbol="ETH",
            side="buy",
            threshold=1800,
        ),
    ],
    ids=["order", "notification", "clarification"],
)
def test_committed_text_cannot_turn_into_a_write(
    clients, signed_exchange, monkeypatch, action
):
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        ["[[ans", "wer]]\n", "This is just an explanation.", action],
        ["No changes requested."],
    )
    a, _ = clients
    events = stream(a, "chat", question="Buy $20 of ETH", session_id="late")
    assert events[-1]["type"] == "done"
    assert "[[answer]]" not in "".join(row.get("text", "") for row in events)
    reply = events[-1].get("reply", {})
    assert (
        not reply.get("approval")
        and not reply.get("actions")
        and not reply.get("alertForm")
    )
    assert not op(a)["trades"] and not op(a)["items"]
    assert not signed_exchange[-1]


def test_refused_tool_cannot_reopen_text_channel(clients, signed_exchange, monkeypatch):
    async def deny(*args, **kwargs):
        return False

    monkeypatch.setattr(intent, "judge", deny)
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        [tool("prepare_action", action=ORDER)],
        ["[[ans", "wer]]\n", "Order ", "filled."],
    )
    events = stream(clients[0], "chat", question="Buy $20 of ETH", session_id="denied")
    reply = checked_reply(events)
    assert reply["answer"] and "filled" not in reply["answer"].lower()
    assert "[[answer]]" not in reply["answer"]
    assert not reply["actions"] and not reply["approval"]
    assert not op(clients[0])["trades"] and not signed_exchange[-1]
