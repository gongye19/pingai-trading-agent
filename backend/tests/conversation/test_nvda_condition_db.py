"""A conditional contract request cannot authorize a separate leverage change."""

import pytest

from app.conversation import agent
from tests.support.http import stream
from tests.support.models import call
from tests.support.nvda import (
    COIN,
    CONTRACT,
    DETAILS,
    INFERRED,
    LEVERAGE,
    QUESTION,
    READINGS,
    configure,
)
from tests.support.readings import by_question
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post, prepare


@pytest.fixture
def nvda(signed_exchange, monkeypatch):
    # The interpreter reads only the user's words in each message.
    by_question(monkeypatch, READINGS)
    return configure(signed_exchange, monkeypatch)


def server_written(answer):
    """A refused write gets only the server's clarification or its fixed note."""
    return answer.startswith(("请确认这笔条件单", agent.NOTHING[0]))


def assert_no_review(client, reply, sent):
    assert not sent
    assert not reply["approval"] and not reply["actions"]
    snapshot = op(client)
    assert not snapshot["trades"] and not snapshot["items"]


@pytest.mark.parametrize(
    "actions",
    [
        [LEVERAGE, INFERRED],
        [INFERRED, LEVERAGE],
        [dict(kind="order", symbol=COIN, side="buy", usd=200)],
        [INFERRED | dict(usd=1000, leverage=5)],
        [INFERRED | dict(symbol="ETH")],
        [INFERRED | dict(direction="below", side="sell")],
    ],
    ids=[
        "leverage-first",
        "order-by-value-first",
        "immediate-order",
        "multiply-by-leverage",
        "wrong-market",
        "opposite-side",
    ],
)
def test_incomplete_condition_has_no_review(clients, nvda, monkeypatch, actions):
    a, _ = clients
    model(monkeypatch, *(prepare(**step) for step in actions), "已执行。")
    reply = post(a, "chat", session_id="nvda", question=QUESTION)
    assert_no_review(a, reply, nvda)
    # The server, not the model, says what happened.
    assert server_written(reply["answer"]) and "已执行" not in reply["answer"]


def test_stream_does_not_claim_an_immediate_leverage_change(clients, nvda, monkeypatch):
    a, _ = clients
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    streamed(
        monkeypatch,
        ["杠杆已调整。", tool("prepare_action", action=LEVERAGE)],
        [tool("prepare_action", action=INFERRED)],
        ["已启动。"],
    )
    *events, last = stream(a, "chat", session_id="nvda", question=QUESTION)
    assert last["type"] == "done"
    reply = last["reply"]
    assert_no_review(a, reply, nvda)
    text = "".join(e["text"] for e in events if e["type"] == "delta") + reply["answer"]
    assert "杠杆已调整" not in text and "已启动" not in text
    assert server_written(reply["answer"])


def test_explicit_immediate_leverage_remains_separate(clients, nvda, monkeypatch):
    a, _ = clients
    model(monkeypatch, prepare(**LEVERAGE), "已调整。")
    reply = post(
        a,
        "chat",
        session_id="settings",
        question="现在只把 xyz:NVDA 的逐仓杠杆设为 5 倍。",
    )
    (card,) = reply["actions"]
    assert card["spec"]["action"] == "leverage" and card["spec"]["leverage"] == 5
    assert not nvda and card["id"] == reply["approval"]["id"]
    done = post(a, "chat/approve", run=reply["approval"]["run"], approve=True)
    assert not done["approval"] and not done["actions"] and not op(a)["items"]
    assert nvda == [
        dict(type="updateLeverage", asset=110000, isCross=False, leverage=5)
    ]


@pytest.fixture
def clarified(clients, signed_exchange, nvda, monkeypatch):
    a, _ = clients
    signed_exchange[1]["maxOrderUsd"] = 300
    stated = dict(symbol=COIN, side="buy", threshold=200, contracts=1, leverage=5)
    model(monkeypatch, call("ask_details", intent="conditional_order", **stated))
    reply = post(a, "chat", session_id="nvda", question=QUESTION)
    assert_no_review(a, reply, nvda)
    assert reply["answer"].startswith("请确认这笔条件单") and reply["alertForm"]
    turn = dict(question=QUESTION, answer=reply["answer"], model=reply["model"])
    chat = dict(id="nvda", title="NVDA", scope=dict(entry="workspace"), turns=[turn])
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    return a


@pytest.mark.parametrize(
    "override",
    [
        dict(symbol="ETH"),
        dict(side="sell"),
        dict(direction="below"),
        dict(threshold=201),
        dict(quantity="0.5"),
        dict(leverage=3),
        dict(cross=True),
        dict(lasts="7d"),
        dict(interval=300),
        dict(usd=200),
    ],
    ids=[
        "market",
        "side",
        "trigger",
        "price",
        "size",
        "leverage",
        "margin",
        "expiry",
        "cadence",
        "usd",
    ],
)
def test_clarified_terms_must_match(clarified, nvda, monkeypatch, override):
    action = CONTRACT | override
    if "usd" in override:
        del action["quantity"]
    model(monkeypatch, prepare(**action), "已处理。")
    reply = post(clarified, "chat", session_id="nvda", question=DETAILS)
    assert_no_review(clarified, reply, nvda)


def test_only_this_session_can_complete_the_contract_request(
    clients, clarified, signed_exchange, nvda, monkeypatch
):
    a, b = clients
    # DETAILS alone gives the terms, but no buy instruction.
    model(monkeypatch, prepare(**CONTRACT), "请确认。")
    other = post(a, "chat", session_id="elsewhere", question=DETAILS)
    assert_no_review(a, other, nvda)

    model(monkeypatch, prepare(**CONTRACT), prepare(**LEVERAGE), "已处理。")
    reply = post(clarified, "chat", session_id="nvda", question=DETAILS)
    (card,) = reply["actions"]
    assert card["kind"] == reply["approval"]["kind"] == "alert"
    assert card["state"] == "draft" and card["id"] == reply["approval"]["id"]
    assert card["spec"]["account"] == signed_exchange[0]
    assert not card["spec"].get("usd")
    for k, v in CONTRACT.items():
        if k != "kind":
            assert card["spec"][k] == v
    decision = dict(run=reply["approval"]["run"], approve=True)
    assert b.post(P + "chat/approve", json=decision).status_code == 404
    assert not op(b)["items"] and not nvda
    done = post(a, "chat/approve", **decision)
    assert not done["approval"] and not done["actions"]
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    (active,) = op(a)["items"]
    assert active["id"] == card["id"] and active["state"] == "active"
    assert active["spec"] == card["spec"]
    assert not op(a)["trades"] and not nvda


@pytest.mark.parametrize(
    "question",
    [
        "英伟达200美元时买一张合约，五倍杠杆",
        "英伟达涨上200买一张合约，逐仓5倍",
        "英伟达价格满200就买一张，五倍杠杆",
        "英伟达价格在200以上再买一张合约，五倍杠杆",
    ],
    ids=["at-price", "rises-to", "reaches", "at-or-above"],
)
def test_price_condition_is_not_a_standalone_leverage_request(
    clients, nvda, monkeypatch, question
):
    a, _ = clients
    model(monkeypatch, prepare(**LEVERAGE), "请补充条件单细节。")
    reply = post(a, "chat", session_id="nvda", question=question)
    assert_no_review(a, reply, nvda)
