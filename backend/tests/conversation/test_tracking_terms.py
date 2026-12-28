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
    segments = tracking.segments(DETAILS, history())
    assert segments == (QUESTION, DETAILS)
    assert not tracking.gaps(tracking.merged(segments))
    assert tracking.mismatch(tracking.merged(segments), Action(**CONTRACT)) is None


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
    assert tracking.mismatch(tracking.merged((QUESTION, DETAILS)), action)


def test_details_alone_carry_no_buy_instruction():
    assert tracking.segments(DETAILS, []) == (DETAILS,)
    assert "side" in tracking.mismatch(tracking.merged((DETAILS,)), Action(**CONTRACT))


def test_only_the_servers_own_clarification_links_earlier_messages():
    # The marker is on the server's reply, never found in the user's wording.
    assert tracking.segments(DETAILS, [(QUESTION, "好的，还需要什么？")]) == (DETAILS,)
    older = [(QUESTION, tracking.clarify(QUESTION, tracking.merged([QUESTION])))]
    too_old = older + [("a", "b"), ("c", "d"), ("e", "f")]
    assert tracking.segments(DETAILS, too_old) == (DETAILS,)
    # Quoted words in any linked message are not the user's terms.
    quoted = f"{DETAILS} 他说“改成30天”"
    linked = tracking.segments(quoted, history())
    assert "30天" not in linked[-1] and tracking.merged(linked)["lasts"] == "24h"


def test_later_message_corrects_an_earlier_term():
    fixed = DETAILS.replace("每60秒", "每5分钟")
    found = tracking.merged((QUESTION, DETAILS, "改成每5分钟检查"))
    assert found["interval"] == 300 == tracking.merged((QUESTION, fixed))["interval"]


SHORT = "帮我跟踪xyz:NVDA 合约价格到200就买"


@pytest.mark.parametrize(
    ("price", "direction"), [("212.9", "below"), ("191.5", "above")]
)
def test_mid_sets_an_unstated_direction(monkeypatch, price, direction):
    from decimal import Decimal

    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal(price))
    found = tracking.resolve(tracking.merged([SHORT]))
    assert (found["direction"], found["auto"], found["price"]) == (
        direction,
        True,
        price,
    )
    assert tracking.gaps(found) == ["size", "expiry", "cadence"]
    form = tracking.form(found)
    assert form | {"missing": None} == dict(
        symbol="xyz:NVDA",
        side="buy",
        threshold=200,
        direction=direction,
        basis="price",
        price=price,
        interval=300,
        lasts="7d",
        missing=None,
    )
    reply = tracking.clarify(SHORT, found)
    assert price in reply and "尚未创建任务" in reply


@pytest.mark.parametrize("price", ["200.00", None])
def test_no_direction_at_the_level_or_without_a_mid(monkeypatch, price):
    from decimal import Decimal

    monkeypatch.setattr(tracking, "mid", lambda coin: price and Decimal(price))
    found = tracking.resolve(tracking.merged([SHORT]))
    assert found["direction"] is None and not found["auto"]
    assert "trigger" in tracking.gaps(found)
    assert tracking.form(found)["direction"] is None
    assert ("正好是" if price else "取不到") in tracking.clarify(SHORT, found)


@pytest.mark.parametrize(
    ("word", "direction", "price"),
    [("跌到", "below", "191.5"), ("涨到", "above", "212.9")],
)
def test_met_stated_direction_is_kept_and_not_started(
    monkeypatch, word, direction, price
):
    from decimal import Decimal

    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal(price))
    question = (
        f"帮我跟踪xyz:NVDA 合约价格{word}200就买入20美元，有效24小时，每60秒检查一次"
    )
    found = tracking.resolve(tracking.merged([question]))
    assert (found["direction"], found["met"], found["auto"]) == (direction, True, False)
    assert tracking.gaps(found) == ["trigger"]
    assert tracking.form(found)["direction"] == direction
    assert "立即触发" in tracking.clarify(question, found)


ZH_FORM = (
    "跟踪 Hyperliquid Testnet xyz:NVDA 永续合约，中间价跌到或低于 200 美元时买入，"
    "{size}，{margin}有效 7 天，每 300 秒检查一次。"
)
EN_FORM = (
    "Track Hyperliquid Testnet xyz:NVDA perpetual. If the mid price is at or below "
    "200 USD, buy {size}, {margin}valid for 7 days, check every 300 seconds."
)


@pytest.mark.parametrize(
    ("text", "size", "margin", "terms"),
    [
        (
            ZH_FORM,
            "实际数量 0.25 NVDA",
            "逐仓 5 倍，",
            dict(quantity="0.25", leverage=5),
        ),
        (ZH_FORM, "名义金额 50 美元", "逐仓 5 倍，", dict(usd=50, leverage=5)),
        (ZH_FORM, "实际数量 0.25 NVDA", "", dict(quantity="0.25")),
        (
            EN_FORM,
            "quantity 0.25 NVDA",
            "5x isolated, ",
            dict(quantity="0.25", leverage=5),
        ),
        (EN_FORM, "50 USD notional", "5x isolated, ", dict(usd=50, leverage=5)),
        (EN_FORM, "quantity 0.25 NVDA", "", dict(quantity="0.25")),
    ],
)
def test_submitted_form_text_is_complete(monkeypatch, text, size, margin, terms):
    from decimal import Decimal

    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal("212.9"))
    question = text.format(size=size, margin=margin)
    assert tracking.segments(question, []) == (question,)
    found = tracking.resolve(tracking.merged([question]))
    assert not tracking.gaps(found) and not found["auto"]
    action = dict(CONTRACT, direction="below", lasts="7d", interval=300) | dict(
        quantity=None, leverage=None, cross=None
    )
    action |= terms | ({"cross": False} if "leverage" in terms else {})
    assert tracking.mismatch(found, Action(**action)) is None
    assert tracking.mismatch(found, Action(**(action | {"direction": "above"})))


def test_no_form_or_new_wording_without_an_exact_market():
    found = tracking.resolve(tracking.merged([QUESTION]))
    assert tracking.form(found) is None
    reply = tracking.clarify(QUESTION, found)
    assert "每 60 秒" in reply and "NVDA，或按" not in reply


def test_known_market_names_the_unit_and_the_form_interval(monkeypatch):
    from decimal import Decimal

    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal("212.9"))
    reply = tracking.clarify(SHORT, tracking.resolve(tracking.merged([SHORT])))
    assert "买入多少 NVDA，或按多少美元名义金额买入" in reply
    assert "每 300 秒" in reply and "二选一" not in reply


REDUCE_BUY = (
    "帮我跟踪xyz:NVDA 合约价格跌到200就买入20美元，{intent}，有效24小时，每60秒检查一次"
)
ALERT = dict(
    kind="alert",
    symbol="xyz:NVDA",
    side="buy",
    threshold=200,
    direction="below",
    usd=20,
    interval=60,
    lasts="24h",
)


@pytest.mark.parametrize(
    ("intent", "stated", "ok", "wrong"),
    [
        ("只减仓", True, True, [None, False]),
        ("仅减仓", True, True, [None, False]),
        ("平空", True, True, [None, False]),
        ("reduce only", True, True, [None, False]),
        ("开多", False, None, [True]),
        ("不要只减仓", False, False, [True]),
    ],
)
def test_reduce_only_is_kept_and_compared(intent, stated, ok, wrong):
    found = tracking.merged([REDUCE_BUY.format(intent=intent)])
    assert not tracking.gaps(found)
    assert tracking.form(found)["reduce"] is stated
    assert tracking.mismatch(found, Action(**ALERT, reduce=ok)) is None
    for flag in wrong:
        assert "reduce" in tracking.mismatch(found, Action(**ALERT, reduce=flag))


@pytest.mark.parametrize(
    ("side", "ok", "wrong"), [("buy", None, True), ("sell", None, False)]
)
def test_unstated_reduce_keeps_the_side_default(side, ok, wrong):
    word = "买入" if side == "buy" else "卖出"
    found = tracking.merged(
        [f"xyz:NVDA 合约跌到200就{word}20美元，有效24小时，每60秒检查一次"]
    )
    assert "reduce" not in tracking.form(found)
    action = ALERT | {"side": side}
    assert tracking.mismatch(found, Action(**action, reduce=ok)) is None
    assert "reduce" in tracking.mismatch(found, Action(**action, reduce=wrong))


def test_open_and_reduce_together_are_asked():
    found = tracking.merged([REDUCE_BUY.format(intent="只减仓，开多")])
    assert tracking.gaps(found) == ["reduce"]
    assert "只减仓还是开仓" in tracking.clarify(REDUCE_BUY, found)


def test_open_short_needs_reduce_false():
    found = tracking.merged(
        ["xyz:NVDA 合约涨到200就卖出20美元开空，有效24小时，每60秒检查一次"]
    )
    action = ALERT | {"side": "sell", "direction": "above"}
    assert tracking.form(found)["reduce"] is False
    assert tracking.mismatch(found, Action(**action, reduce=False)) is None
    for flag in (None, True):
        assert "reduce" in tracking.mismatch(found, Action(**action, reduce=flag))


@pytest.mark.parametrize(
    "intent",
    [
        "不要开空",
        "禁止开空",
        "不要开仓",
        "别开空",
        "don't open a short",
        "no new position",
    ],
)
def test_negated_open_means_reduce_only(intent):
    found = tracking.merged(
        [f"xyz:NVDA 合约涨到200就卖出20美元，{intent}，有效24小时，每60秒检查一次"]
    )
    action = ALERT | {"side": "sell", "direction": "above"}
    assert tracking.form(found)["reduce"] is True
    assert "reduce" in tracking.mismatch(found, Action(**action, reduce=False))
    for flag in (None, True):
        assert tracking.mismatch(found, Action(**action, reduce=flag)) is None


@pytest.mark.parametrize(
    "intent",
    ["不要反手开空", "禁止反向开仓", "不能自动开空", "不要做空", "don't flip short"],
)
def test_unparsed_negated_open_is_asked(intent):
    text = f"xyz:NVDA 合约涨到200就卖出20美元，{intent}，有效24小时，每60秒检查一次"
    found = tracking.merged([text])
    assert tracking.gaps(found) == ["reduce"]
    assert "reduce" not in tracking.form(found)
    assert "只减仓还是开仓" in tracking.clarify(text, found)
    action = ALERT | {"side": "sell", "direction": "above"}
    for flag in (None, True, False):
        assert "reduce" in tracking.mismatch(found, Action(**action, reduce=flag))


@pytest.mark.parametrize(
    "text",
    [
        "xyz:NVDA 合约中间价不低于200时开空卖出20美元，有效24小时，每60秒检查一次",
        "xyz:NVDA 合约中间价不高于200时卖出20美元，有效24小时，每60秒检查一次",
    ],
)
def test_direction_negations_are_not_open_negations(text):
    assert "reduce" not in tracking.gaps(tracking.merged([text]))
