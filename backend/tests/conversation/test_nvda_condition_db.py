"""A conditional contract request cannot authorize a separate leverage change."""

import pytest

from app.market import markets
from tests.support.http import stream
from tests.support.streaming import streamed, tool
from tests.support.workspace import model, op, post, prepare

QUESTION = "英伟达到200就买一张合约 五倍杠杆"
COIN = "xyz:NVDA"
LEVERAGE = dict(kind="leverage", symbol=COIN, leverage=5, cross=False)
INFERRED = dict(
    kind="alert",
    symbol=COIN,
    direction="above",
    threshold=200,
    side="buy",
    usd=200,
    lasts="7d",
)


@pytest.fixture
def nvda(signed_exchange, monkeypatch):
    _, _, info, sent = signed_exchange
    rows = markets.directory()
    row = dict(rows[0], coin=COIN, base="NVDA", dex="xyz", szDecimals=3)
    monkeypatch.setattr(markets, "directory", lambda: rows + [row])
    info["allMids"][COIN] = "195"
    info[("meta", "xyz")] = {"universe": [{"name": COIN, "szDecimals": 3}]}
    info["perpDexs"] = [None, {"name": "xyz"}]
    info["replies"] = {
        "updateLeverage": {"status": "ok", "response": {"type": "default"}}
    }
    return sent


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
    assert reply["answer"] and "已执行" not in reply["answer"]


def test_stream_does_not_claim_an_immediate_leverage_change(clients, nvda, monkeypatch):
    a, _ = clients
    model(monkeypatch, "unused")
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
