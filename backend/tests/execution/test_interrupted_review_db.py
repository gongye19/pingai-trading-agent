"""A stop between writing a review and saving its approval must retire the card."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest

from app.conversation import agent, tools
from tests.support.http import stream
from tests.support.readings import from_action, read
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post


@pytest.mark.parametrize(
    ("question", "action"),
    [
        ("买 20 美元 ETH", dict(kind="order", symbol="ETH", side="buy", usd=20)),
        (
            "24 小时内 ETH 跌到 1900 时买 20 美元",
            dict(
                kind="alert",
                symbol="ETH",
                side="buy",
                usd=20,
                direction="below",
                threshold=1900,
                lasts="24h",
            ),
        ),
    ],
    ids=["order", "armed-alert"],
)
def test_late_review(clients, signed_exchange, monkeypatch, question, action):
    a, _ = clients
    submitted = signed_exchange[-1]
    token = dict(session_id="edit", request_id=str(uuid4()))
    if action["kind"] == "alert":
        read(
            monkeypatch,
            from_action(question, action),
            dict(act="cancel", task="tracking"),
        )
    model(monkeypatch, "fixture")
    streamed(monkeypatch, ["Review", tool("prepare_action", action=action)])
    written = Event()
    ask, dispatch = agent.ask, tools.dispatch
    turn = None

    async def track_turn(*args, **kwargs):
        nonlocal turn
        turn = asyncio.current_task()
        return await ask(*args, **kwargs)

    def delayed_return(*args, **kwargs):
        card = dispatch(*args, **kwargs)
        written.set()
        # The database write is durable. Keep the worker from returning its card
        # until the ordinary reply has received cancellation from /chat/stop.
        deadline = monotonic() + 5
        while not turn.cancelling() and monotonic() < deadline:
            sleep(0.005)
        return card

    monkeypatch.setattr(agent, "ask", track_turn)
    monkeypatch.setattr(tools, "dispatch", delayed_return)
    trade = action["kind"] == "order"
    collection = "trades" if trade else "items"
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(stream, a, "chat", **token, question=question)
        assert written.wait(5)
        (card,) = op(a)[collection]
        assert card["state"] == ("review" if trade else "draft")
        assert post(a, "chat/stop", **token)["stopped"]
        assert first.result(timeout=5)[-1]["status"] == 409

    streamed(monkeypatch, ["只解释。"])
    done = stream(
        a,
        "chat",
        session_id=token["session_id"],
        request_id=str(uuid4()),
        question="取消买单，只解释，不要交易",
        prior_questions=[question],
    )[-1]
    assert done["type"] == "done" and not done["reply"]["approval"]
    if trade:
        result = post(a, "trade", id=card["id"], operation="confirm")
        assert not submitted and result["state"] == "rejected"
    else:
        start = dict(id=card["id"], revision=card["revision"], action="start")
        assert a.post(P + "command", json=start).status_code == 409
        assert op(a)["items"][0]["state"] == "cancelled"
        assert not op(a)["trades"] and not submitted
