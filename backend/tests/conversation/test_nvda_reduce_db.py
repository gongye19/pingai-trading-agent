"""Preserve the user's opening and closing instructions on conditional orders."""

import pytest

from app.conversation import agent
from tests.support.models import call
from tests.support.nvda import COIN, configure
from tests.support.readings import by_question
from tests.support.workspace import model, op, post, prepare

BUY = "帮我跟踪xyz:NVDA 合约价格跌到200就买入20美元，"
SELL = "帮我跟踪xyz:NVDA 合约价格涨到200就卖出20美元，"
SCHEDULE = "，有效24小时，每60秒检查一次，只触发一次。"


def understood(question, text, buying):
    """What the interpreter reads: the order, and whether it may open a position
    in the user's words (`text`, such as 只减仓 or 开空)."""
    intent = text.removesuffix(SCHEDULE)
    terms = dict(
        symbols=[dict(ticker=COIN, quote="xyz:NVDA")],
        trigger=dict(
            price=200,
            direction="below" if buying else "above",
            direction_quote="跌到200" if buying else "涨到200",
            quote="跌到200" if buying else "涨到200",
        ),
        trade=dict(
            side="buy" if buying else "sell", quote="买入" if buying else "卖出"
        ),
        amount=dict(value=20, unit="usd", quote="20美元"),
        reduce=dict(only=intent != "开空", quote=intent),
    )
    if SCHEDULE in question:
        terms["lasts"] = dict(period="24h", quote="有效24小时")
        terms["cadence"] = dict(seconds=60, quote="每60秒")
    return dict(act="new", task="tracking", terms=terms)


@pytest.fixture
def conditional_order(clients, signed_exchange, monkeypatch):
    a, _ = clients
    sent = configure(signed_exchange, monkeypatch)

    def ask(text, *, side="buy", then=(), **proposal):
        buying = side == "buy"
        question = (BUY if buying else SELL) + text
        signed_exchange[2]["allMids"][COIN] = "212.9" if buying else "195"
        action = prepare(
            kind="alert",
            symbol=COIN,
            side=side,
            direction="below" if buying else "above",
            threshold=200,
            basis="price",
            usd=20,
            interval=60,
            lasts="24h",
            **proposal,
        )
        seen = model(monkeypatch, action, *then, "请确认。")
        by_question(monkeypatch, {question: understood(question, text, buying)})
        reply = post(a, "chat", session_id="conditional", question=question)
        state = op(a)
        assert not sent and not state["trades"]
        return reply, state["items"], seen

    return ask


@pytest.mark.parametrize("intent", ["只减仓", "仅减仓", "平空"])
def test_incomplete_buy_preserves_reduce_only(conditional_order, intent):
    # The opening proposal is refused; the model then asks with the stated terms.
    stated = dict(symbol=COIN, side="buy", threshold=200, usd=20, reduce=True)
    asks = call("ask_details", intent="conditional_order", **stated)
    reply, items, seen = conditional_order(intent, then=[asks])
    assert len(seen) == 2 and not items
    assert not reply["actions"] and not reply["approval"]
    assert agent.NOTHING[0] not in reply["answer"]
    form = reply["alertForm"]
    assert form["side"] == "buy" and form["usd"] == 20
    assert form.get("reduce") is True


@pytest.mark.parametrize("intent", ["只减仓", "仅减仓"])
@pytest.mark.parametrize(
    "proposal", [{}, {"reduce": False}], ids=["omitted", "opposite"]
)
def test_close_short_cannot_be_reviewed_as_opening_buy(
    conditional_order, intent, proposal
):
    reply, items, _ = conditional_order(intent + SCHEDULE, **proposal)
    assert not reply["approval"] and not reply["actions"] and not items


def test_matching_close_short_has_one_reduce_only_review(conditional_order):
    reply, items, _ = conditional_order("只减仓" + SCHEDULE, reduce=True)
    (draft,) = items
    (card,) = reply["actions"]
    assert draft["id"] == card["id"] == reply["approval"]["id"]
    assert draft["kind"] == "alert" and draft["state"] == "draft"
    for spec in (draft["spec"], card["spec"]):
        assert spec["side"] == "buy" and spec.get("reduce") is True


@pytest.mark.parametrize(
    "intent",
    [
        "不要开空",
        "禁止开空",
        "不要开仓",
        "不要反手开空",
        "禁止反向开仓",
        "不能自动开空",
    ],
)
def test_negated_open_must_not_allow_a_short(conditional_order, intent):
    reply, items, _ = conditional_order(intent + SCHEDULE, side="sell", reduce=False)
    assert not reply["approval"] and not reply["actions"] and not items


@pytest.mark.parametrize(
    "proposal",
    [{}, {"reduce": None}, {"reduce": True}],
    ids=["omitted", "null", "close"],
)
def test_open_short_requires_explicit_non_reducing_sell(conditional_order, proposal):
    reply, items, _ = conditional_order("开空" + SCHEDULE, side="sell", **proposal)
    assert not reply["approval"] and not reply["actions"] and not items


def test_matching_open_short_has_one_non_reducing_review(conditional_order):
    reply, items, _ = conditional_order("开空" + SCHEDULE, side="sell", reduce=False)
    (draft,) = items
    (card,) = reply["actions"]
    assert draft["id"] == card["id"] == reply["approval"]["id"]
    assert draft["kind"] == "alert" and draft["state"] == "draft"
    for spec in (draft["spec"], card["spec"]):
        assert spec["side"] == "sell" and spec.get("reduce") is False
