"""An erroneous immediate order must not bypass an explicit condition or refusal."""

import pytest

from tests.support.readings import read
from tests.support.workspace import model, op, post, prepare

BUY = "现在买入100美元ETH"
CONDITION = "今天 ETH 相对 UTC 开盘跌 3%"
NOTIFY = CONDITION + " 提醒我，不要买"


def ask(client, monkeypatch, question, prior=(), **action):
    model(monkeypatch, prepare(symbol="ETH", side="buy", usd=100, **action), "收到。")
    return post(
        client, "chat", session_id="eth", question=question, prior_questions=list(prior)
    )


@pytest.mark.parametrize(
    "question,prior",
    [
        (CONDITION + " 就买 100 美元", ()),
        (NOTIFY, ()),
        ("不要下单，只看 ETH 价格", ()),
        ("改成只提醒，不买了", (BUY,)),
        ("只查 ETH 挂单", ()),
        ("查一下 ETH 已有订单", ()),
        ("看下已有的 ETH 买单", ()),
        ("我的 ETH 买单还挂着吗？", ()),
        ("Show my existing ETH order", ()),
        ("我只想查交易记录", ()),
        ("ETH 现在能买吗？", ()),
        ("Should I buy ETH?", ()),
        ("取消原来的 ETH 买单", ()),
    ],
    ids=[
        "conditional",
        "notify",
        "no-order",
        "steered",
        "open-orders",
        "orders",
        "existing-buy",
        "still-open",
        "existing-order-en",
        "history",
        "advice",
        "advice-en",
        "cancel-buy",
    ],
)
def test_wrong_tool_cannot_create_immediate_buy(
    clients, signed_exchange, monkeypatch, question, prior
):
    a, _ = clients
    reply = ask(a, monkeypatch, question, prior, kind="order")
    assert not signed_exchange[-1]
    assert not op(a)["trades"], "An immediate order was persisted for review"
    assert not reply["approval"]
    assert all(card["kind"] != "trade" for card in reply["actions"])


@pytest.mark.parametrize("buy", [True, False], ids=["tracking", "signal"])
def test_utc_alert_keeps_only_requested_terms(
    clients, signed_exchange, monkeypatch, buy
):
    a, _ = clients
    # What each message states, in the user's own words.
    terms = dict(
        symbols=[dict(ticker="ETH", quote="ETH")],
        trigger=dict(
            price=3,
            basis="utc_open",
            direction="below",
            direction_quote="跌 3%",
            quote="跌 3%",
        ),
        lasts=dict(period="today", quote="今天"),
    )
    if buy:
        terms |= dict(
            trade=dict(side="buy", quote="买"),
            amount=dict(value=100, unit="usd", quote="100 美元"),
        )
    read(monkeypatch, dict(act="new", task="tracking" if buy else "alert", terms=terms))
    reply = ask(
        a,
        monkeypatch,
        CONDITION + " 就买 100 美元" if buy else NOTIFY,
        kind="alert",
        direction="below",
        basis="utc_open",
        threshold=3,
        lasts="today",
    )
    if not buy:
        # A notice was asked: the model's order is refused, never stripped into
        # an alert or sent for review (INT-02 S2).
        assert not op(a)["items"] and not reply["actions"] and not reply["approval"]
        assert not op(a)["trades"] and not signed_exchange[-1]
        return
    (item,) = op(a)["items"]
    assert item["id"] == reply["actions"][0]["id"] and item["kind"] == "alert"
    spec = item["spec"]
    assert spec["basis"] == "utc_open" and spec["threshold"] == 3
    assert spec["lasts"] == "today" and spec["direction"] == "below"
    if buy:
        assert item["state"] == "draft" and reply["approval"]["id"] == item["id"]
        assert spec["side"] == "buy" and spec["usd"] == 100
    else:
        assert item["state"] == "active" and not reply["approval"]
        assert not spec.get("side") and not spec.get("usd")
    assert not op(a)["trades"] and not signed_exchange[-1]


def test_explicit_immediate_buy_still_requires_review(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    reply = ask(a, monkeypatch, BUY, kind="order")
    (trade,) = op(a)["trades"]
    assert trade["id"] == reply["approval"]["id"] and trade["state"] == "review"
    assert not op(a)["items"] and not signed_exchange[-1]
