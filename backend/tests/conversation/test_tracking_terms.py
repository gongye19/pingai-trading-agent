"""Conditional order terms are compared with the user's words, never inferred."""

import pytest

from app.contracts import Action, direct_order_requested
from app.conversation import tracking
from app.market import markets

QUESTION = "英伟达到200就买一张合约 五倍杠杆"
DETAILS = (
    "Hyperliquid Testnet xyz:NVDA 永续，1张就是实际数量1 NVDA，"
    "中间价涨到或高于200美元，逐仓5倍，有效24小时，每60秒检查一次"
)
CONTRACT = dict(
    kind="alert",
    symbol="xyz:NVDA",
    side="buy",
    threshold=200,
    direction="above",
    interval=60,
    lasts="24h",
    quantity="1",
    leverage=5,
    cross=False,
)


@pytest.fixture(autouse=True)
def listed(monkeypatch):
    monkeypatch.setattr(
        markets, "venue", lambda c: {"coin": c} if c in ("xyz:NVDA", "ETH") else None
    )


@pytest.mark.parametrize(
    "question",
    [
        "现在只把 xyz:NVDA 的逐仓杠杆设为 5 倍。",
        "把 ETH 杠杆提高到 5 倍",
        "ETH 改成 3 倍全仓",
        "先把 ETH 杠杆调到 5 倍，然后买 100 美元 ETH",
    ],
)
def test_explicit_leverage_change_stays_available(question):
    assert tracking.leverage_only(question)


@pytest.mark.parametrize(
    "question",
    [
        QUESTION,
        "英伟达200美元时买一张合约，五倍杠杆",
        "英伟达涨上200买一张合约，逐仓5倍",
        "英伟达价格满200就买一张，五倍杠杆",
        "英伟达价格在200以上再买一张合约，五倍杠杆",
    ],
)
def test_price_condition_keeps_leverage_on_the_order(question):
    assert tracking.extended(question) and not tracking.leverage_only(question)
    reply = tracking.clarify(question, tracking.merged([question]))
    assert reply.startswith(tracking.ZH) and "\n- " in reply


@pytest.mark.parametrize(
    "question", ["买 100 美元 ETH，限价设到 1900", "买入 20 美元 ETH"]
)
def test_immediate_orders_are_not_conditions(question):
    assert direct_order_requested(question)


def test_first_question_keeps_given_terms_and_asks_the_rest():
    found = tracking.merged([QUESTION])
    assert tracking.gaps(found) == [
        "market",
        "trigger",
        "size",
        "margin",
        "expiry",
        "cadence",
    ]
    reply = tracking.clarify(QUESTION, found)
    for kept in ("买入", "1 张", "200 美元", "5 倍杠杆"):
        assert kept in reply
    assert "尚未创建任务、调整杠杆或下单" in reply


def history():
    return [(QUESTION, tracking.clarify(QUESTION, tracking.merged([QUESTION])))]


def test_same_session_details_complete_the_order():
    segments = tracking.pending(DETAILS, history())
    assert segments == (QUESTION, DETAILS)
    assert not tracking.gaps(tracking.merged(segments))
    assert tracking.mismatch(segments, Action(**CONTRACT)) is None


@pytest.mark.parametrize(
    "override",
    [
        dict(direction="below"),
        dict(threshold=201),
        dict(quantity="0.5"),
        dict(leverage=3),
        dict(cross=True),
        dict(lasts="7d"),
        dict(interval=300),
        dict(quantity=None, usd=200),
    ],
)
def test_any_changed_term_is_refused(override):
    action = Action(**(CONTRACT | override))
    assert tracking.mismatch((QUESTION, DETAILS), action)


def test_details_alone_carry_no_buy_instruction():
    assert tracking.pending(DETAILS, []) is None
    assert "side" in tracking.mismatch((DETAILS,), Action(**CONTRACT))


@pytest.mark.parametrize("question", ["算了", "BTC 现在多少钱？"])
def test_unrelated_follow_up_ends_the_clarification(question):
    assert tracking.pending(question, history()) is None


def test_later_message_corrects_an_earlier_term():
    fixed = DETAILS.replace("每60秒", "每5分钟")
    found = tracking.merged((QUESTION, DETAILS, "改成每5分钟检查"))
    assert found["interval"] == 300 == tracking.merged((QUESTION, fixed))["interval"]
