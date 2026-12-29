"""Conditional order terms come from the stored draft: the task reading of the
user's own words, each number checked against them. Never inferred."""

from decimal import Decimal

import pytest

from app.contracts import Action, direct_order_requested
from app.conversation import task_state, tracking
from app.market import markets
from tests.support.readings import valid

QUESTION = "英伟达到200就买一张合约 五倍杠杆"
FIRST = dict(
    act="new",
    task="tracking",
    terms=dict(
        symbols=[dict(ticker="NVDA", quote="英伟达")],
        trigger=dict(price=200, quote="到200"),
        trade=dict(side="buy", quote="买"),
        amount=dict(value=1, unit="contracts", quote="一张合约"),
        leverage=dict(times=5, quote="五倍杠杆"),
    ),
)
DETAILS = (
    "Hyperliquid Testnet xyz:NVDA 永续，1张就是实际数量1 NVDA，"
    "中间价涨到或高于200美元，逐仓5倍，有效24小时，每60秒检查一次"
)
MORE = dict(
    act="update",
    task="tracking",
    terms=dict(
        symbols=[dict(ticker="xyz:NVDA", quote="xyz:NVDA")],
        amount=dict(value=1, unit="quantity", quote="实际数量1 NVDA"),
        trigger=dict(
            price=200,
            direction="above",
            direction_quote="涨到或高于200美元",
            quote="涨到或高于200美元",
        ),
        margin=dict(mode="isolated", quote="逐仓"),
        leverage=dict(times=5, quote="5倍"),
        lasts=dict(period="24h", quote="有效24小时"),
        cadence=dict(seconds=60, quote="每60秒"),
    ),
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
    monkeypatch.setattr(tracking, "mid", lambda coin: None)


def draft(*steps):
    """The open draft after each (message, reading) in turn."""
    current = None
    for question, reading in steps:
        reading = valid(reading)
        current = task_state.apply(current, reading, question, question).draft
    return current


def found(*steps):
    return tracking.resolve(tracking.from_draft(draft(*steps)))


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
    "question", ["买 100 美元 ETH，限价设到 1900", "买入 20 美元 ETH"]
)
def test_immediate_orders_are_not_conditions(question):
    assert direct_order_requested(question)


def test_first_question_keeps_given_terms_and_asks_the_rest():
    terms = found((QUESTION, FIRST))
    assert tracking.gaps(terms) == [
        "market",
        "trigger",
        "size",
        "margin",
        "expiry",
        "cadence",
    ]
    reply = tracking.clarify(QUESTION, terms)
    assert reply.startswith(tracking.ZH) and "\n- " in reply
    for kept in ("买入", "1 张", "200 美元", "5 倍杠杆"):
        assert kept in reply
    assert "尚未创建任务、调整杠杆或下单" in reply
    # The web form reads the kept terms from the second line (contract counts);
    # the Testnet perp is named on the last line (INT-02 S3a.2).
    lines = reply.split("\n")
    assert lines[1].startswith("已记下：") and "，1 张，" in lines[1]
    assert lines[-1] == "市场：Hyperliquid Testnet 永续。"


def test_same_session_details_complete_the_order():
    terms = found((QUESTION, FIRST), (DETAILS, MORE))
    assert not tracking.gaps(terms)
    assert tracking.mismatch(terms, Action(**CONTRACT)) is None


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
        dict(side="sell", reduce=False),
        dict(symbol="ETH"),
    ],
)
def test_any_changed_term_is_refused(override):
    action = Action(**(CONTRACT | override))
    assert tracking.mismatch(found((QUESTION, FIRST), (DETAILS, MORE)), action)


def test_details_alone_carry_no_buy_instruction():
    terms = found((DETAILS, MORE | {"act": "new"}))
    assert "side" in tracking.gaps(terms)
    assert "side" in tracking.mismatch(terms, Action(**CONTRACT))


def test_a_later_message_corrects_an_earlier_term():
    fix = "改成每5分钟检查"
    change = dict(
        act="update", task="tracking", terms=dict(cadence=dict(seconds=300, quote=fix))
    )
    terms = found((QUESTION, FIRST), (DETAILS, MORE), (fix, change))
    assert terms["interval"] == 300
    assert "cadence" in tracking.mismatch(terms, Action(**CONTRACT))


def test_a_size_quoted_beside_contracts_is_not_a_quantity():
    wrong = dict(value=1, unit="quantity", quote="一张合约")
    reading = FIRST | {"terms": FIRST["terms"] | {"amount": wrong}}
    outcome = task_state.apply(None, valid(reading), QUESTION, QUESTION)
    assert outcome.rejected == ["amount"] and "amount" not in outcome.draft["terms"]


SHORT = "帮我跟踪xyz:NVDA 合约价格到200就买"
SHORT_READING = dict(
    act="new",
    task="tracking",
    terms=dict(
        symbols=[dict(ticker="xyz:NVDA", quote="xyz:NVDA")],
        trigger=dict(price=200, quote="到200"),
        trade=dict(side="buy", quote="买"),
    ),
)


@pytest.mark.parametrize(
    ("price", "direction"), [("212.9", "below"), ("191.5", "above")]
)
def test_mid_sets_an_unstated_direction(monkeypatch, price, direction):
    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal(price))
    terms = found((SHORT, SHORT_READING))
    assert (terms["direction"], terms["auto"], terms["price"]) == (
        direction,
        True,
        price,
    )
    # A plain order may leave its expiry and cadence to the approval card.
    assert tracking.gaps(terms) == ["size"]
    form = tracking.form(terms)
    assert form | {"missing": None} == dict(
        symbol="xyz:NVDA",
        side="buy",
        threshold=200,
        direction=direction,
        basis="price",
        market="perp",
        price=price,
        interval=300,
        lasts="7d",
        missing=None,
    )
    reply = tracking.clarify(SHORT, terms)
    assert price in reply and "尚未创建任务" in reply


@pytest.mark.parametrize("price", ["200.00", None])
def test_no_direction_at_the_level_or_without_a_mid(monkeypatch, price):
    monkeypatch.setattr(tracking, "mid", lambda coin: price and Decimal(price))
    terms = found((SHORT, SHORT_READING))
    assert terms["direction"] is None and not terms["auto"]
    assert "trigger" in tracking.gaps(terms)
    assert tracking.form(terms)["direction"] is None
    assert ("正好是" if price else "取不到") in tracking.clarify(SHORT, terms)


@pytest.mark.parametrize(
    ("word", "direction", "price"),
    [("跌到", "below", "191.5"), ("涨到", "above", "212.9")],
)
def test_met_stated_direction_is_kept_and_not_started(
    monkeypatch, word, direction, price
):
    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal(price))
    question = f"帮我跟踪xyz:NVDA 合约价格{word}200就买入20美元"
    reading = dict(
        act="new",
        task="tracking",
        terms=dict(
            symbols=[dict(ticker="xyz:NVDA", quote="xyz:NVDA")],
            trigger=dict(
                price=200, direction=direction, direction_quote=word, quote=f"{word}200"
            ),
            trade=dict(side="buy", quote="买入"),
            amount=dict(value=20, unit="usd", quote="20美元"),
        ),
    )
    terms = found((question, reading))
    assert (terms["direction"], terms["met"], terms["auto"]) == (direction, True, False)
    assert tracking.gaps(terms) == ["trigger"]
    # Already met: the form does not prefill the direction; the user chooses (04).
    assert tracking.form(terms)["direction"] is None
    assert "立即触发" in tracking.clarify(question, terms)


ZH_FORM = (
    "跟踪 Hyperliquid Testnet xyz:NVDA 永续合约，中间价跌到或低于 200 美元时买入，"
    "{size}，{margin}有效 7 天，每 300 秒检查一次。"
)


@pytest.mark.parametrize(
    ("size", "amount", "margin", "terms"),
    [
        (
            "实际数量 0.25 NVDA",
            dict(value="0.25", unit="quantity", quote="实际数量 0.25 NVDA"),
            "逐仓 5 倍，",
            dict(quantity="0.25", leverage=5),
        ),
        (
            "名义金额 50 美元",
            dict(value=50, unit="usd", quote="名义金额 50 美元"),
            "逐仓 5 倍，",
            dict(usd=50, leverage=5),
        ),
        (
            "实际数量 0.25 NVDA",
            dict(value="0.25", unit="quantity", quote="实际数量 0.25 NVDA"),
            "",
            dict(quantity="0.25"),
        ),
    ],
)
def test_submitted_form_text_is_complete(monkeypatch, size, amount, margin, terms):
    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal("212.9"))
    question = ZH_FORM.format(size=size, margin=margin)
    said = dict(
        symbols=[dict(ticker="xyz:NVDA", quote="xyz:NVDA")],
        trigger=dict(
            price=200,
            direction="below",
            direction_quote="跌到或低于 200 美元",
            quote="跌到或低于 200 美元",
        ),
        trade=dict(side="buy", quote="买入"),
        amount=amount,
        lasts=dict(period="7d", quote="有效 7 天"),
        cadence=dict(seconds=300, quote="每 300 秒"),
    )
    if margin:
        said |= dict(
            leverage=dict(times=5, quote="5 倍"),
            margin=dict(mode="isolated", quote="逐仓"),
        )
    result = found((question, dict(act="new", task="tracking", terms=said)))
    assert not tracking.gaps(result) and not result["auto"]
    action = dict(CONTRACT, direction="below", lasts="7d", interval=300) | dict(
        quantity=None, leverage=None, cross=None
    )
    action |= terms | ({"cross": False} if "leverage" in terms else {})
    assert tracking.mismatch(result, Action(**action)) is None
    assert tracking.mismatch(result, Action(**(action | {"direction": "above"})))


def test_no_form_without_an_exact_market():
    terms = found((QUESTION, FIRST))
    assert tracking.form(terms) is None
    reply = tracking.clarify(QUESTION, terms)
    assert "每 60 秒" in reply and "NVDA，或按" not in reply


def test_known_market_names_the_unit_and_the_form_interval(monkeypatch):
    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal("212.9"))
    reply = tracking.clarify(SHORT, found((SHORT, SHORT_READING)))
    assert "买入多少 NVDA，或按多少美元名义金额买入" in reply
    assert "二选一" not in reply


PLAIN = "帮我跟踪xyz:NVDA 合约价格跌到200就买入20美元，有效24小时，每60秒检查一次"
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


def plain_reading(side="buy", **extra):
    return dict(
        act="new",
        task="tracking",
        terms=dict(
            symbols=[dict(ticker="xyz:NVDA", quote="xyz:NVDA")],
            trigger=dict(
                price=200, direction="below", direction_quote="跌到200", quote="跌到200"
            ),
            trade=dict(side=side, quote="买入"),
            amount=dict(value=20, unit="usd", quote="20美元"),
            lasts=dict(period="24h", quote="有效24小时"),
            cadence=dict(seconds=60, quote="每60秒"),
        )
        | extra,
    )


@pytest.mark.parametrize(
    ("only", "ok", "wrong"), [(True, True, [None, False]), (False, False, [True])]
)
def test_reduce_only_is_kept_and_compared(only, ok, wrong):
    reading = plain_reading(reduce=dict(only=only, quote="买入"))
    terms = found((PLAIN, reading))
    assert not tracking.gaps(terms)
    assert tracking.form(terms)["reduce"] is only
    assert tracking.mismatch(terms, Action(**ALERT, reduce=ok)) is None
    for flag in wrong:
        assert "reduce" in tracking.mismatch(terms, Action(**ALERT, reduce=flag))


@pytest.mark.parametrize(
    ("side", "ok", "wrong"), [("buy", None, True), ("sell", None, False)]
)
def test_unstated_reduce_keeps_the_side_default(side, ok, wrong):
    terms = found((PLAIN, plain_reading(side)))
    assert "reduce" not in tracking.form(terms)
    action = ALERT | {"side": side}
    assert tracking.mismatch(terms, Action(**action, reduce=ok)) is None
    assert "reduce" in tracking.mismatch(terms, Action(**action, reduce=wrong))


def test_a_plain_dollar_order_leaves_expiry_and_cadence_to_the_card():
    question = "xyz:NVDA 跌到200就买入20美元"
    reading = plain_reading()
    del reading["terms"]["lasts"], reading["terms"]["cadence"]
    terms = found((question, reading))
    assert not tracking.gaps(terms)
    for lasts, interval in (("today", 300), (None, 60), ("30d", 900)):
        action = Action(**(ALERT | dict(lasts=lasts, interval=interval)))
        assert tracking.mismatch(terms, action) is None


def test_a_percent_move_order_is_compared_as_a_percent():
    question = "If ETH drops 3% today, buy $100 of it."
    reading = dict(
        act="new",
        task="tracking",
        terms=dict(
            symbols=[dict(ticker="ETH", quote="ETH")],
            trigger=dict(
                price=3,
                direction="below",
                direction_quote="drops",
                basis="utc_open",
                quote="drops 3%",
            ),
            trade=dict(side="buy", quote="buy"),
            amount=dict(value=100, unit="usd", quote="$100"),
            lasts=dict(period="today", quote="today"),
        ),
    )
    terms = found((question, reading))
    assert not tracking.gaps(terms) and tracking.form(terms) is None
    order = dict(
        kind="alert",
        symbol="ETH",
        side="buy",
        basis="utc_open",
        threshold=3,
        direction="below",
        usd=100,
        lasts="today",
    )
    assert tracking.mismatch(terms, Action(**order)) is None
    for change in (dict(basis="price"), dict(threshold=4), dict(direction="above")):
        assert tracking.mismatch(terms, Action(**(order | change)))
    assert "较 UTC 当日开盘跌 3% 时触发" in tracking.clarify("跌", terms)
