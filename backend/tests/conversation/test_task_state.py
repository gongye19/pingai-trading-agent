"""Draft rules for idea checks and backtests. No database, model or provider."""

import asyncio
import json
from decimal import Decimal

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from app.conversation import interpreter, task_state, task_text
from app.conversation.interpreter import Reading, Terms
from app.conversation.interpreter import read as real_read
from tests.support.models import plan

ASK = "测试下这个策略，过去90天，GOOGL 跌3% 买入，每笔100美元，按前收算，本金10000美元"
TERMS = dict(
    symbols=[dict(ticker="GOOGL", quote="GOOGL")],
    window=dict(days=90, quote="过去90天"),
    side=dict(side="long", quote="买入"),
    entry=dict(rule="跌3% 买入", direction="drops", pct=3, quote="跌3% 买入"),
    basis=dict(kind="previous_close", quote="按前收算"),
    amount=dict(value=100, unit="usd", quote="每笔100美元"),
    capital=dict(usd=10000, quote="本金10000美元"),
)


def reading(act="new", task="strategy", **terms):
    return Reading.model_validate(
        dict(act=act, task=task, market="unstated", terms=terms)
    )


def apply(draft, said, act="new", task="strategy", started=None, **terms):
    return task_state.apply(
        draft, reading(act, task, **terms), said, said, started=started
    )


def stored(outcome):
    """As the store returns it: with an id, so the next change is a new version."""
    return outcome.draft | {"id": "d1"}


def held(text, hold):
    draft = stored(apply(None, f"{ASK}，{text}", **TERMS, hold=hold))
    return draft


@pytest.mark.parametrize(
    "quote,said,ok",
    [
        ("10", "每笔 100 美元", False),
        ("100", "每笔 100 美元", True),
        ("1", "本金1万", False),
        ("000", "本金1,000", False),
        ("5", "跌1.5%", False),
        ("60天", "过去30-60天", False),
        ("3%", "跌13%", False),
        ("90 days", "GOOGL, 90 days", True),
        ("90天", "GOOGL，90天。", True),
        ("100", "单笔100，拿一天", True),
        ("单笔提到一百", "把单笔提到一百，先放着别开始", True),
        ("三", "三十天", False),
        ("过去90天", "助手说过去90天", True),
        ("90天", "", False),
        ("", "过去90天", False),
    ],
)
def test_quote_never_cuts_a_longer_number(quote, said, ok):
    assert task_state.located(quote, said) is ok


@pytest.mark.parametrize(
    "text,numbers",
    [
        ("每笔100美元", {100}),
        ("本金1万", {10000}),
        ("本金一万五千", {15000}),
        ("10k", {10000}),
        ("5百美元", {500}),
        ("三点五", {Decimal("3.5")}),
        ("百分之三", {3}),
        ("-1000", {-1000}),
        ("BTC-5", {5}),
        ("1,000.5", {Decimal("1000.5")}),
    ],
)
def test_numbers_keep_their_scale_and_sign(text, numbers):
    assert task_state.figures(text) == numbers


@pytest.mark.parametrize(
    "text,days",
    [
        ("过去三个月", {90}),
        ("近两年", {730}),
        ("last 45 days", {45}),
        ("过去半年", {180}),
        ("over half a year", {180}),
        ("十二周", {84}),
    ],
)
def test_windows_in_calendar_days(text, days):
    assert task_state.durations(text) == days


def test_terms_must_be_in_the_users_words():
    said = "回测 GOOGL 跌3%买入"
    outcome = apply(
        None,
        said,
        symbols=[dict(ticker="GOOGL", quote="GOOGL")],
        window=dict(days=90, quote="过去90天"),  # The assistant's words.
        amount=dict(value=10, unit="usd", quote="10"),
    )
    assert set(outcome.draft["terms"]) == {"symbols"}
    assert outcome.rejected == ["window", "amount"]


def test_a_quoted_number_must_be_the_terms_number():
    said = "每笔100美元，过去90天"
    outcome = apply(
        None,
        said,
        amount=dict(value=10, unit="usd", quote="每笔100美元"),
        window=dict(days=30, quote="过去90天"),
    )
    assert outcome.rejected == ["window", "amount"] and not outcome.draft["terms"]


def test_complete_user_terms_start_and_hold_to_end_needs_confirmation():
    plain = stored(
        apply(None, f"{ASK}，持有4天", **TERMS, hold=dict(sessions=4, quote="持有4天"))
    )
    assert task_state.ready(plain, "new")
    to_end = held(
        "全程锁仓，期间一股都别抛", dict(to_end=True, quote="全程锁仓，期间一股都别抛")
    )
    assert not task_state.ready(to_end, "new")
    assert task_state.needs_confirmation(to_end)
    assert task_state.hold_sessions(to_end) == 90


def test_offer_then_confirm_binds_to_that_version():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    offered = draft | {"offered": draft["version"]}
    confirmed = task_state.apply(
        offered, reading("confirm"), "就照你写的执行这次回测吧", ""
    )
    assert confirmed.confirmed and task_state.ready(confirmed.draft, "confirm")
    # Confirming a version that was never offered, or a changed one, does nothing.
    assert not task_state.apply(draft, reading("confirm"), "确认", "").confirmed
    changed = apply(
        offered, "改成180天", act="update", window=dict(days=180, quote="改成180天")
    )
    assert changed.draft["version"] == 2 and changed.draft["offered"] is None
    late = task_state.apply(stored(changed), reading("confirm"), "确认", "")
    assert not late.confirmed and not task_state.ready(late.draft, "confirm")


def test_confirming_something_else_is_not_about_the_draft():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    offered = draft | {"offered": draft["version"]}
    outcome = task_state.apply(offered, reading("confirm", "none"), "确认", "")
    assert outcome.act == "other" and not outcome.confirmed
    assert (
        task_state.apply(offered, reading("cancel", "none"), "取消", "").act == "other"
    )


def test_confirm_with_a_change_is_a_change():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    offered = draft | {"offered": draft["version"]}
    outcome = apply(
        offered,
        "确认，但本金改成2万",
        act="confirm",
        capital=dict(usd=20000, quote="本金改成2万"),
    )
    assert outcome.act == "update" and not outcome.confirmed
    assert outcome.draft["version"] == 2 and outcome.draft["confirmed"] is None


def test_deferring_with_changes_keeps_them_and_voids_the_confirmation():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    confirmed = draft | {"offered": 1, "confirmed": 1}
    said = "把单笔提到一百，先放着别开始"
    outcome = apply(
        confirmed,
        said,
        act="defer",
        amount=dict(value=100, unit="usd", quote="单笔提到一百"),
    )
    assert outcome.act == "defer" and outcome.draft["version"] == 2
    assert outcome.draft["confirmed"] is None
    assert not task_state.ready(outcome.draft, outcome.act)


def test_a_rejected_change_voids_the_confirmation():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    confirmed = draft | {"offered": 1, "confirmed": 1}
    outcome = apply(
        confirmed, "本金改一下", act="update", capital=dict(usd=500, quote="本金五百")
    )
    assert outcome.rejected == ["capital"] and outcome.draft["version"] == 2
    assert outcome.draft["confirmed"] is None


def test_discussion_and_cancel():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    talk = apply(
        draft,
        "如果改成ETH会怎样",
        act="discuss",
        symbols=[dict(ticker="ETH", quote="ETH")],
    )
    assert talk.draft is draft and not talk.changed
    gone = task_state.apply(draft, reading("cancel"), "算了不测了", "")
    assert gone.cancelled and gone.draft["state"] == "cancelled"


def test_a_change_after_a_run_tests_the_same_terms_again():
    started = held("持有4天", dict(sessions=4, quote="持有4天")) | {"state": "started"}
    outcome = apply(
        None,
        "一样的算法挪到微软 MSFT 身上",
        act="update",
        started=started,
        symbols=[dict(ticker="MSFT", quote="MSFT")],
    )
    terms = outcome.draft["terms"]
    assert terms["symbols"]["value"][0]["ticker"] == "MSFT"
    assert terms["window"] == started["terms"]["window"]
    assert task_state.ready(outcome.draft, "update")


@pytest.mark.parametrize(
    "hold,amount,basis,reason",
    [
        (dict(to_end=True, quote="一直持有"), None, None, "hold_to_end_too_long"),
        (
            dict(sessions=4, quote="持有4天"),
            dict(value=1, unit="contracts", quote="1张"),
            None,
            "amount_unit",
        ),
        (
            dict(sessions=4, quote="持有4天"),
            None,
            dict(kind="last_buy", quote="上次买入价"),
            "basis_unsupported",
        ),
    ],
)
def test_terms_the_backtest_cannot_express_block_it(hold, amount, basis, reason):
    terms = TERMS | dict(window=dict(days=400, quote="过去400天"), hold=hold)
    said = f"{ASK}，过去400天，持有4天，一直持有，1张，上次买入价"
    if amount:
        terms["amount"] = amount
    if basis:
        terms["basis"] = basis
    draft = stored(apply(None, said, **terms))
    assert task_state.blocked(draft) == reason
    assert not task_state.ready(draft | {"offered": 1, "confirmed": 1}, "confirm")
    text = task_text.blocked(draft, reason, True)
    assert (
        text.startswith("尚未开始")
        and "365" not in text
        or reason == "hold_to_end_too_long"
    )


def test_holding_to_the_end_is_never_cut_to_365():
    draft = stored(
        apply(
            None,
            f"{ASK}，过去400天，一直持有",
            **TERMS
            | dict(
                window=dict(days=400, quote="过去400天"),
                hold=dict(to_end=True, quote="一直持有"),
            ),
        )
    )
    assert task_state.blocked(draft) == "hold_to_end_too_long"
    assert "不会截断成 365" in task_text.blocked(draft, "hold_to_end_too_long", True)


def test_plan_must_match_every_stated_term():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    good = plan(days=90, hold=90, capital=10000, amount=100)
    assert task_state.plan_mismatch(draft, good) == []
    assert task_state.plan_mismatch(
        draft, plan(days=90, hold=4, capital=10000, amount=100)
    ) == ["hold"]
    assert task_state.plan_mismatch(
        draft, plan(days=90, hold=90, capital=10000, amount=10)
    ) == ["amount"]
    wrong = plan(
        symbol="GOOG", days=45, hold=90, capital=10000, amount=100, side="short"
    )
    assert task_state.plan_mismatch(draft, wrong) == ["symbols", "window", "side"]
    other_basis = plan(
        days=90, hold=90, capital=10000, amount=100, basis="Session open"
    )
    assert task_state.plan_mismatch(draft, other_basis) == ["basis"]


def test_offer_fills_only_missing_terms():
    terms = {k: v for k, v in TERMS.items() if k != "window"}
    draft = stored(
        apply(None, f"{ASK}，持有4天", **terms, hold=dict(sessions=4, quote="持有4天"))
    )
    assert task_state.missing(draft) == ["window"]
    new, conflicts = task_state.offer(draft, Terms(window=dict(days=90)))
    assert not conflicts and new["terms"]["window"]["source"] == "offer"
    assert task_state.needs_confirmation(new) and new["version"] == 2
    _, conflicts = task_state.offer(draft, Terms(capital=dict(usd=1)))
    assert conflicts == ["capital"]
    assert "（建议）" in task_text.recap(new | {"offered": 2}, True)


def test_recap_states_every_term_once():
    draft = held("一直持有", dict(to_end=True, quote="一直持有"))
    text = task_text.recap(draft, True)
    assert text.startswith("请确认回测条款：GOOGL，回测过去 90 天")
    assert "较前收跌 3% 时买入" in text and "每笔 100 美元，本金 10,000 美元" in text
    assert "一直持有到回测结束" in text and text.count("？") == 0
    english = task_text.recap(draft, False)
    assert english.startswith("Please confirm the backtest: GOOGL, the past 90 days")


def test_idea_symbols_must_be_the_users():
    said = "生物科技板块过去 60 天有没有跑赢大盘"
    draft = stored(
        apply(
            None,
            said,
            task="idea",
            symbols=[dict(ticker="XBI", quote="生物科技板块")],
            window=dict(days=60, quote="过去 60 天"),
            hypothesis=dict(text="生物科技跑赢大盘", quote="有没有跑赢大盘"),
            benchmark=dict(ticker="SPY", quote="大盘"),
        )
    )
    idea = type("Idea", (), dict(symbols=["XBI", "SPY"], days=60))
    assert task_state.idea_mismatch(draft, idea) == []
    extra = type("Idea", (), dict(symbols=["XBI", "SPY", "QQQ"], days=30))
    assert task_state.idea_mismatch(draft, extra) == ["symbols", "window"]
    # A benchmark the user named cannot be dropped from the check.
    alone = type("Idea", (), dict(symbols=["XBI"], days=60))
    assert task_state.idea_mismatch(draft, alone) == ["symbols"]


def test_nested_values_are_decoded_once_and_strictly():
    terms = json.dumps(dict(window=dict(days=90, quote="90天")))
    assert (
        Reading.model_validate(
            dict(act="new", task="idea", market="unstated", terms=terms)
        ).terms.window.days
        == 90
    )
    for bad in (
        '{"window":{"days":90,"quote":"x"},"window":{"days":30,"quote":"y"}}',
        '{"window":',
        json.dumps(terms),
        "window 90",
    ):
        with pytest.raises(ValidationError):
            Reading.model_validate(
                dict(act="new", task="idea", market="unstated", terms=bad)
            )


def reply(*parts, finish="tool_call"):
    seen = []

    def respond(messages, info):
        seen.append(messages)
        return ModelResponse(parts=list(parts), finish_reason=finish)

    return FunctionModel(respond), seen


GOOD = (
    '{"act":"new","task":"idea","market":"unstated",'
    '"terms":{"window":{"days":90,"quote":"90天"}}}'
)
# The market type is required: a reading that leaves it out is not a reading.
NO_MARKET = '{"act":"new","task":"idea","terms":{"window":{"days":90,"quote":"90天"}}}'


@pytest.mark.parametrize(
    "parts,finish,ok",
    [
        ([ToolCallPart("reading", GOOD)], "tool_call", True),
        ([ToolCallPart("reading", GOOD)], "stop", True),
        ([ToolCallPart("reading", GOOD)], None, False),
        ([ToolCallPart("reading", GOOD)], "length", False),
        ([ToolCallPart("reading", GOOD)], "content_filter", False),
        (
            [
                ToolCallPart(
                    "reading",
                    '{"act":"cancel","act":"new","task":"idea","market":"unstated"}',
                )
            ],
            "tool_call",
            False,
        ),
        (
            [
                ToolCallPart(
                    "reading",
                    '{"act":"new","task":"idea","market":"unstated","terms":{"window":{"days":9,"days":90,"quote":"90天"}}}',
                )
            ],
            "tool_call",
            False,
        ),
        (
            [
                ToolCallPart("reading", GOOD),
                ToolCallPart(
                    "reading", '{"act":"cancel","task":"idea","market":"unstated"}'
                ),
            ],
            "tool_call",
            False,
        ),
        (
            [ToolCallPart("reading", '{"act":"new","terms":{"window":')],
            "tool_call",
            False,
        ),
        ([TextPart("new idea")], "stop", False),
        ([ToolCallPart("reading", NO_MARKET)], "tool_call", False),
    ],
)
def test_one_request_and_one_unambiguous_reading(monkeypatch, parts, finish, ok):
    model, seen = reply(*parts, finish=finish)
    monkeypatch.setattr(interpreter, "connect", lambda: (model, {}))
    result = asyncio.run(real_read("90天", (), "", None))
    assert (result is not None) is ok and len(seen) == 1


def test_no_key_or_timeout_is_no_reading(monkeypatch):
    monkeypatch.setattr(interpreter, "connect", lambda: (None, None))
    assert asyncio.run(real_read("确认", (), "", None)) is None

    async def slow(messages, info):
        await asyncio.sleep(1)

    monkeypatch.setattr(interpreter, "SECONDS", 0.01)
    monkeypatch.setattr(interpreter, "connect", lambda: (FunctionModel(slow), {}))
    assert asyncio.run(real_read("确认", (), "", None)) is None


def test_confirm_counts_only_for_a_recapped_version():
    draft = stored(
        apply(None, f"{ASK}，持有4天", **TERMS, hold=dict(sessions=4, quote="持有4天"))
    )
    assert task_state.ready(draft, "new") and task_state.ready(draft, "update")
    assert not task_state.ready(draft, "confirm")
    offered = draft | {"offered": draft["version"]}
    confirmed = task_state.apply(offered, reading("confirm"), "确认", "").draft
    assert task_state.ready(confirmed, "confirm")


@pytest.mark.parametrize(
    "quote,unit,ok",
    [
        ("每笔100股", "usd", False),
        ("100 shares", "usd", False),
        ("每笔100欧元", "usd", False),
        ("每笔100%", "usd", False),
        ("每笔100元", "usd", False),
        ("每笔100美元", "usd", True),
        ("单笔100", "usd", True),
        ("每笔100张", "contracts", True),
        ("每笔100美元", "contracts", False),
    ],
)
def test_explicit_units_must_agree(quote, unit, ok):
    term = Terms(amount=dict(value=100, unit=unit, quote=quote)).amount
    assert task_state.verified("amount", term, quote) is ok


@pytest.mark.parametrize(
    "said,quote,unit,ok",
    [
        # The unit beside the number counts even when the quote leaves it out.
        ("每笔100股", "100", "usd", False),
        ("每笔100张", "100", "usd", False),
        ("每笔100 shares", "100", "usd", False),
        ("每笔100欧元", "100", "usd", False),
        ("每笔100%", "100", "usd", False),
        ("每笔€100", "100", "usd", False),
        ("每笔100股", "100", "quantity", True),
        # Another number's unit in the same quote is not this number's.
        ("跌3% 买入100美元", "跌3% 买入100美元", "usd", True),
        ("跌3% 买入100 USD", "跌3% 买入100 USD", "usd", True),
        ("跌3% 买入100", "跌3% 买入100", "usd", True),
        ("每笔$100", "100", "usd", True),
        ("每笔100美元", "100", "contracts", False),
        # The same number with two kinds of unit is not guessed.
        ("先买100股，每笔100美元", "100", "usd", False),
        ("先买100股，每笔100美元", "100", "quantity", False),
        ("先买100股，每笔100美元", "每笔100美元", "usd", True),
    ],
)
def test_the_unit_beside_the_number_decides(said, quote, unit, ok):
    term = Terms(amount=dict(value=100, unit=unit, quote=quote)).amount
    assert task_state.verified("amount", term, said) is ok


@pytest.mark.parametrize(
    "said,ok",
    [
        ("本金1万", True),
        ("本金1万美元", True),
        ("本金1万股", False),
        ("本金€1万", False),
    ],
)
def test_capital_is_only_dollars(said, ok):
    term = Terms(capital=dict(usd=10000, quote="1万")).capital
    assert task_state.verified("capital", term, said) is ok


def test_raw_finish_reason_decides_for_a_real_provider():
    from types import SimpleNamespace as NS

    real = dict(provider_name="openai", finish_reason="tool_call")
    assert interpreter.finished(
        NS(**real, provider_details={"finish_reason": "tool_calls"})
    )
    assert interpreter.finished(NS(**real, provider_details={"finish_reason": "stop"}))
    # A missing or null value the client filled in is not the provider's.
    assert not interpreter.finished(NS(**real, provider_details=None))
    assert not interpreter.finished(
        NS(**real, provider_details={"finish_reason": "abort"})
    )
    assert interpreter.finished(
        NS(provider_name=None, finish_reason="tool_call", provider_details=None)
    )
    assert not interpreter.finished(
        NS(provider_name=None, finish_reason=None, provider_details=None)
    )


@pytest.mark.parametrize(
    "terms",
    [{}, dict(window=dict(days=90, quote="还是过去90天"))],
    ids=["plain", "same-window"],
)
@pytest.mark.parametrize("state", ["offered", "confirmed"])
def test_postponing_voids_an_offer_or_confirmation(state, terms):
    draft = stored(
        apply(None, f"{ASK}，持有4天", **TERMS, hold=dict(sessions=4, quote="持有4天"))
    )
    draft |= {"offered": draft["version"]}
    if state == "confirmed":
        draft |= {"confirmed": draft["version"]}
    said = "还是过去90天，先搁置，我还没决定"
    later = task_state.apply(draft, reading("defer", **terms), said, said)
    assert later.changed and later.draft["offered"] is None
    assert later.draft["confirmed"] is None
    # Even a postponement the reading tied to no task voids it.
    loose = task_state.apply(draft, reading("defer", "none"), said, said)
    assert loose.draft["offered"] is None and loose.draft["confirmed"] is None
    again = task_state.apply(later.draft, reading("confirm"), "确认", "确认")
    assert not again.confirmed and not task_state.ready(again.draft, "confirm")


# Price alerts and conditional orders (INT-02 S2).
ORDER_ASK = "ETH 跌到 2000 美元就买入 100 美元，有效 7 天，每 5 分钟检查一次"
ORDER = dict(
    symbols=[dict(ticker="ETH", quote="ETH")],
    trigger=dict(
        price=2000,
        direction="below",
        direction_quote="跌到 2000 美元",
        quote="跌到 2000 美元",
    ),
    trade=dict(side="buy", quote="买入"),
    amount=dict(value=100, unit="usd", quote="100 美元"),
    lasts=dict(period="7d", quote="有效 7 天"),
    cadence=dict(seconds=300, quote="每 5 分钟"),
)


def order(said=ORDER_ASK, act="new", draft=None, **change):
    return apply(draft, said, act, "tracking", **(ORDER | change))


def test_a_complete_order_in_the_users_words_is_ready():
    outcome = order()
    assert not outcome.rejected and not task_state.missing(outcome.draft)
    assert not task_state.blocked(outcome.draft)
    assert task_state.ready(outcome.draft, "new")


@pytest.mark.parametrize(
    "said,term,ok",
    [
        # A percent move is never a price, and a price is never a percent move.
        ("ETH 跌 3% 就买", dict(trigger=dict(price=3, quote="跌 3%")), False),
        (
            "ETH 跌 3% 就买",
            dict(trigger=dict(price=3, basis="utc_open", quote="跌 3%")),
            True,
        ),
        (
            "ETH 跌百分之三就买",
            dict(trigger=dict(price=3, basis="utc_open", quote="跌百分之三")),
            True,
        ),
        (
            "ETH 跌到 3 美元",
            dict(trigger=dict(price=3, basis="utc_open", quote="跌到 3 美元")),
            False,
        ),
        ("ETH 跌到 1,940 就买", dict(trigger=dict(price=1940, quote="1,940")), True),
        ("ETH 跌 3% 就买", dict(trigger=dict(price=1940, quote="跌 3%")), False),
        # Each size keeps its unit: dollars, the coin itself, or contracts.
        ("买 2 张", dict(amount=dict(value=2, unit="usd", quote="买 2 张")), False),
        ("买 2 张", dict(amount=dict(value=2, unit="quantity", quote="2 张")), False),
        ("买 2 张", dict(amount=dict(value=2, unit="contracts", quote="2 张")), True),
        ("买 $2", dict(amount=dict(value=2, unit="contracts", quote="$2")), False),
        (
            "买 0.5 ETH",
            dict(amount=dict(value="0.5", unit="quantity", quote="0.5 ETH")),
            True,
        ),
        ("买 3% 仓位", dict(amount=dict(value=3, unit="usd", quote="3%")), False),
        # An order's size names its unit; the coin's name is a quantity (04).
        ("买入 25 ETH", dict(amount=dict(value=25, unit="usd", quote="25 ETH")), False),
        ("买入 25", dict(amount=dict(value=25, unit="usd", quote="买入 25")), False),
        ("买入 25", dict(amount=dict(value=25, unit="quantity", quote="25")), False),
        ("买入 25U", dict(amount=dict(value=25, unit="usd", quote="25U")), True),
        # USDT is a coin, not a dollar unit. A dollar sign before a coin name is
        # dollars of that coin, never a quantity of it (04).
        (
            "买入 25 USDT",
            dict(amount=dict(value=25, unit="usd", quote="25 USDT")),
            False,
        ),
        (
            "买入 $25 ETH",
            dict(amount=dict(value=25, unit="usd", quote="$25 ETH")),
            True,
        ),
        (
            "买入 $25 ETH",
            dict(amount=dict(value=25, unit="quantity", quote="$25 ETH")),
            False,
        ),
        (
            "买入 25 USDC",
            dict(amount=dict(value=25, unit="usd", quote="25 USDC")),
            True,
        ),
        # A length of time or a multiple is never the trigger price (04).
        ("持续 7 天", dict(trigger=dict(price=7, quote="持续 7 天")), False),
        ("每 300 秒", dict(trigger=dict(price=300, quote="每 300 秒")), False),
        ("2倍", dict(trigger=dict(price=2, quote="2倍")), False),
        ("有效 5 天", dict(leverage=dict(times=5, quote="有效 5 天")), False),
        ("leverage 5", dict(leverage=dict(times=5, quote="leverage 5")), True),
        ("leverage = 5", dict(leverage=dict(times=5, quote="leverage = 5")), True),
        # A space ends an English unit word; it does not join it to the next (04).
        (
            "Actually use 15 USD instead.",
            dict(amount=dict(value=15, unit="usd", quote="15 USD")),
            True,
        ),
        (
            "买 0.01 ETH instead",
            dict(amount=dict(value="0.01", unit="quantity", quote="0.01 ETH")),
            True,
        ),
        (
            "valid 24 h then stop",
            dict(lasts=dict(period="24h", quote="24 h")),
            True,
        ),
        ("5x", dict(leverage=dict(times=5, quote="5x")), True),
        ("每 25 秒", dict(amount=dict(value=25, unit="usd", quote="每 25 秒")), False),
        ("逐仓25倍", dict(amount=dict(value=25, unit="usd", quote="逐仓25倍")), False),
        ("每 25 秒", dict(cadence=dict(seconds=1500, quote="每 25 秒")), False),
        ("每 25 秒", dict(cadence=dict(seconds=60, quote="每 25 秒")), False),
        ("每 300 分钟", dict(cadence=dict(seconds=18000, quote="每 300 分钟")), True),
        ("每 300 分钟", dict(cadence=dict(seconds=300, quote="每 300 分钟")), False),
        ("每小时检查", dict(cadence=dict(seconds=3600, quote="每小时")), True),
        (
            "every 2 hours",
            dict(cadence=dict(seconds=7200, quote="every 2 hours")),
            True,
        ),
        ("持续 24 分钟", dict(lasts=dict(period="24h", quote="持续 24 分钟")), False),
        (
            "今天，每 24 分钟",
            dict(lasts=dict(period="today", quote="今天，每 24 分钟")),
            False,
        ),
        ("五倍杠杆", dict(leverage=dict(times=5, quote="五倍杠杆")), True),
        ("五倍杠杆", dict(leverage=dict(times=3, quote="五倍杠杆")), False),
        ("有效24小时", dict(lasts=dict(period="24h", quote="有效24小时")), True),
        # Latin units end before Chinese text too (00, real GLM run).
        ("24h内有效", dict(lasts=dict(period="24h", quote="24h内有效")), True),
        ("每5min检查", dict(cadence=dict(seconds=300, quote="每5min检查")), True),
        ("300s一次", dict(cadence=dict(seconds=300, quote="300s一次")), True),
        ("300shares", dict(cadence=dict(seconds=300, quote="300shares")), False),
        ("有效一周", dict(lasts=dict(period="7d", quote="有效一周")), True),
        ("有效7天", dict(lasts=dict(period="30d", quote="有效7天")), False),
        ("今天有效", dict(lasts=dict(period="today", quote="今天")), True),
        ("每5分钟", dict(cadence=dict(seconds=300, quote="每5分钟")), True),
        ("每 60 秒", dict(cadence=dict(seconds=60, quote="每 60 秒")), True),
        ("每5分钟", dict(cadence=dict(seconds=600, quote="每5分钟")), False),
    ],
)
def test_order_terms_are_checked_against_the_users_words(said, term, ok):
    eth = [dict(ticker="ETH", quote="买")] if "买" in said else None
    outcome = apply(None, said, "new", "tracking", symbols=eth, **term)
    (name,) = term
    assert (name in outcome.draft["terms"]) is ok
    assert (outcome.rejected == [name]) is not ok


def test_one_number_written_once_cannot_be_the_price_and_the_size():
    said = "ETH 到 100 美元就买"
    outcome = apply(
        None,
        said,
        "new",
        "tracking",
        trigger=dict(price=100, quote="到 100 美元"),
        amount=dict(value=100, unit="usd", quote="100 美元"),
    )
    assert sorted(outcome.rejected) == ["amount", "trigger"]
    said = "ETH 到 100 就买 100 美元"
    outcome = apply(
        None,
        said,
        "new",
        "tracking",
        trigger=dict(price=100, quote="到 100"),
        amount=dict(value=100, unit="usd", quote="100 美元"),
    )
    assert not outcome.rejected


def test_an_alert_keeps_no_order_terms():
    said = "ETH 跌到 2000 美元提醒我，买入 100 美元"
    kept = ("symbols", "trigger", "trade", "amount")
    outcome = apply(None, said, "new", "alert", **{n: ORDER[n] for n in kept})
    assert set(outcome.draft["terms"]) == {"symbols", "trigger"}
    assert not outcome.rejected


def test_turning_an_alert_into_an_order_carries_the_trigger_and_voids_approval():
    said = "ETH 跌到 2000 美元提醒我，有效 7 天"
    alert = stored(
        apply(
            None,
            said,
            "new",
            "alert",
            symbols=ORDER["symbols"],
            trigger=ORDER["trigger"],
            lasts=ORDER["lasts"],
        )
    )
    alert |= {"offered": 1, "confirmed": 1}
    change = "改成到时买入 100 美元"
    outcome = apply(
        alert,
        change,
        "update",
        "tracking",
        trade=dict(side="buy", quote="买入"),
        amount=dict(value=100, unit="usd", quote="100 美元"),
    )
    draft = outcome.draft
    assert draft["kind"] == "tracking" and draft["id"] is None and outcome.changed
    assert set(draft["terms"]) == {"symbols", "trigger", "lasts", "trade", "amount"}
    assert draft["offered"] is None and draft["confirmed"] is None


@pytest.mark.parametrize(
    "change,gaps",
    [
        (dict(trade=None), ["trade"]),
        (dict(amount=dict(value=1, unit="contracts", quote="1")), ["amount"]),
        (dict(leverage=dict(times=5, quote="5")), ["margin"]),
        (dict(margin=dict(mode="cross", quote="买入")), ["leverage"]),
        # A detailed order states its expiry and cadence; a dollar order need not.
        (dict(lasts=None, cadence=None), []),
        (
            dict(
                lasts=None,
                cadence=None,
                amount=dict(value="0.5", unit="quantity", quote="0.5"),
            ),
            ["lasts", "cadence"],
        ),
    ],
)
def test_what_a_conditional_order_still_needs(change, gaps):
    said = ORDER_ASK + "；数量 0.5 ETH；1 张；5 倍"
    terms = {n: t for n, t in (ORDER | change).items() if t is not None}
    draft = apply(None, said, "new", "tracking", **terms).draft
    assert task_state.missing(draft) == gaps


@pytest.mark.parametrize(
    "change,reason",
    [
        (
            dict(
                symbols=[
                    dict(ticker="ETH", quote="ETH"),
                    dict(ticker="BTC", quote="BTC"),
                ]
            ),
            "one_symbol",
        ),
        (
            dict(trigger=dict(price=2000, other_price=True, quote="跌到 2000 美元")),
            "other_price",
        ),
        (
            dict(
                reduce=dict(only=True, quote="买入"),
                leverage=dict(times=5, quote="5 倍"),
                margin=dict(mode="cross", quote="买入"),
            ),
            "reduce_leverage",
        ),
    ],
)
def test_orders_that_cannot_run_as_stated(change, reason):
    said = ORDER_ASK + " BTC 5 倍"
    draft = apply(None, said, "new", "tracking", **(ORDER | change)).draft
    assert task_state.blocked(draft) == reason
    assert task_text.blocked(draft, reason, True).startswith("尚未创建")


def test_an_alert_proposal_is_compared_with_the_draft():
    from app.contracts import Action

    said = "ETH 跌到 2000 美元提醒我"
    draft = apply(
        None,
        said,
        "new",
        "alert",
        symbols=ORDER["symbols"],
        trigger=dict(price=2000, quote="2000 美元"),
    ).draft
    ok = dict(kind="alert", symbol="ETH", threshold=2000, direction="below")
    assert task_state.alert_mismatch(draft, Action(**ok)) == []
    # A direction, expiry or cadence the user left open is the model's.
    loose = ok | dict(direction="above", lasts="today", interval=900)
    assert task_state.alert_mismatch(draft, Action(**loose)) == []
    assert task_state.alert_mismatch(draft, Action(**(ok | {"symbol": "BTC"}))) == [
        "symbols"
    ]
    assert task_state.alert_mismatch(draft, Action(**(ok | {"threshold": 2001}))) == [
        "trigger"
    ]
    armed = ok | dict(side="buy", usd=100)
    assert task_state.alert_mismatch(draft, Action(**armed)) == ["trade"]


def test_the_order_recap_says_approval_still_comes_first():
    draft = order().draft
    text = task_text.recap(draft, True)
    assert text.startswith(
        "请确认条件单条款：标的 ETH；市场：Hyperliquid Testnet 永续；"
        "跌到或低于 2,000 美元时触发；买入"
    )
    assert "批准前不会下单" in text
    assert "有效期 7 天" in text and "每 300 秒检查一次" in text
    assert task_text.cancelled(draft, True) == "已取消待定的条件单，未启动任何任务。"


NEWS_ASK = "每小时在 Hacker News 上找 ETH 的新闻"
NEWS_TERMS = dict(
    search=dict(query="ETH", quote="ETH 的新闻"),
    source=dict(name="Hacker News", quote="Hacker News"),
    cadence=dict(seconds=3600, quote="每小时"),
)


@pytest.mark.parametrize(
    "said,term,ok",
    [
        (
            "在 Hacker News 上找",
            dict(source=dict(name="Hacker News", quote="Hacker News")),
            True,
        ),
        ("在 HN 上找", dict(source=dict(name="Hacker News", quote="HN")), True),
        ("在推特上找", dict(source=dict(name="X", quote="推特")), True),
        ("在 X 上找", dict(source=dict(name="X", quote="X")), True),
        (
            "在 Hacker News 上找",
            dict(source=dict(name="X", quote="Hacker News")),
            False,
        ),
        ("找 next 消息", dict(source=dict(name="X", quote="next")), False),
        (
            "在雅虎财经找",
            dict(source=dict(name="Yahoo Finance", quote="雅虎财经")),
            True,
        ),
        ("每天早上9点", dict(daily=dict(at="09:00", quote="每天早上9点")), True),
        ("每天晚上9点", dict(daily=dict(at="21:00", quote="每天晚上9点")), True),
        ("每天晚上9点", dict(daily=dict(at="09:00", quote="每天晚上9点")), False),
        ("每天 9:30", dict(daily=dict(at="09:30", quote="每天 9:30")), True),
        ("每天 9 次", dict(daily=dict(at="09:00", quote="每天 9 次")), False),
        ("每两小时", dict(cadence=dict(seconds=7200, quote="每两小时")), True),
        ("每 2 小时", dict(cadence=dict(seconds=7200, quote="每 2 小时")), True),
        ("每 2 小时", dict(cadence=dict(seconds=3600, quote="每 2 小时")), False),
    ],
)
def test_news_terms_are_checked_against_the_users_words(said, term, ok):
    outcome = apply(None, said, "new", "news", **term)
    (name,) = term
    assert (name in outcome.draft["terms"]) is ok


def test_what_a_scheduled_search_still_needs():
    def gaps(**terms):
        draft = apply(None, NEWS_ASK + " 每天9点", "new", "news", **terms).draft
        return task_state.missing(draft), task_state.blocked(draft)

    source, cadence = NEWS_TERMS["source"], NEWS_TERMS["cadence"]
    search = NEWS_TERMS["search"]
    daily = dict(at="09:00", quote="每天9点")
    assert gaps(search=search) == (["source", "schedule"], None)
    assert gaps(search=search, source=source, daily=daily) == ([], None)
    both = gaps(search=search, source=source, cadence=cadence, daily=daily)
    assert both == ([], "news_schedule")
    # Terms read for another kind are not part of a scheduled search.
    other = apply(None, NEWS_ASK, "new", "news", trigger=dict(price=1, quote="1"))
    assert "trigger" not in other.draft["terms"]


@pytest.mark.parametrize(
    "change,wrong",
    [
        ({}, []),
        (dict(query="BTC"), ["search"]),
        (dict(source="X"), ["source"]),
        (dict(interval=7200), ["cadence"]),
        (dict(dailyAt="09:00"), ["cadence"]),
        (dict(symbol="ETH", side="buy"), ["search"]),
    ],
)
def test_a_proposed_search_is_compared_with_the_draft(change, wrong):
    from app.contracts import Action

    draft = apply(None, NEWS_ASK, "new", "news", **NEWS_TERMS).draft
    base = dict(kind="task", query="eth", source="Hacker News", interval=3600)
    action = Action(**(base | change))
    assert task_state.news_mismatch(draft, action) == wrong


def test_a_daily_search_runs_in_the_default_zone():
    from app.contracts import Action

    terms = dict(NEWS_TERMS, daily=dict(at="09:00", quote="每天9点"))
    del terms["cadence"]
    draft = apply(None, NEWS_ASK + " 每天9点", "new", "news", **terms).draft
    base = dict(kind="task", query="ETH", source="Hacker News", dailyAt="09:00")
    assert task_state.news_mismatch(draft, Action(**base)) == []
    moved = Action(**base, zone="America/New_York")
    assert task_state.news_mismatch(draft, moved) == ["daily"]
    assert task_text.recap(draft, True).startswith(
        "请确认定时检索条款：检索 ETH；来源 Hacker News；每天 09:00（香港时间）"
    )


@pytest.mark.parametrize(
    "said,ticker,quote,ok",
    [
        ("换到 xyz:NVDA 永续", "ETH", "xyz:NVDA", False),
        ("aaa:NVDA 永续", "xyz:NVDA", "aaa:NVDA", False),
        ("xyz:ETH 跌到 1900", "ETH", "xyz:ETH", False),
        ("btc 跌到 1900", "ETH", "btc", False),
        ("NVDA 跌到 190", "xyz:NVDA", "NVDA", True),
        ("英伟达跌到 190", "xyz:NVDA", "英伟达", True),
        ("Bitcoin 跌到 1900", "BTC-USD", "Bitcoin", True),
    ],
)
def test_a_typed_asset_code_must_be_the_ticker(said, ticker, quote, ok):
    symbols = [dict(ticker=ticker, quote=quote)]
    outcome = apply(None, said, "new", "alert", symbols=symbols)
    assert ("symbols" in outcome.draft["terms"]) is ok


def test_spot_is_never_turned_into_a_perp():
    said = "ETH 现货跌到 1900 美元就买 25 美元"
    terms = dict(
        symbols=[dict(ticker="ETH", quote="ETH")],
        market=dict(kind="spot", quote="现货"),
        trigger=dict(price=1900, quote="1900 美元"),
        trade=dict(side="buy", quote="买"),
        amount=dict(value=25, unit="usd", quote="25 美元"),
    )
    order = apply(None, said, "new", "tracking", **terms).draft
    assert task_state.blocked(order) == "spot_market"
    assert task_text.blocked(order, "spot_market", True).startswith("尚未创建")
    # A later change to the amount keeps the stated market, and the block.
    more = dict(amount=dict(value=30, unit="usd", quote="30 美元"))
    later = apply(order | {"id": 1}, "金额改成 30 美元", "update", "tracking", **more)
    assert task_state.blocked(later.draft) == "spot_market"
    # A notify-only alert on a share's own price is fine; on a listed coin it is not.
    alert = {n: terms[n] for n in ("symbols", "market", "trigger")}
    draft = apply(None, said, "new", "alert", **alert).draft
    assert task_state.blocked(draft) == "spot_market"
    stock = draft["terms"]["symbols"]["value"][0] | {"listed": False}
    draft["terms"]["symbols"]["value"] = [stock]
    assert task_state.blocked(draft) is None


def test_a_direction_without_the_users_words_is_asked():
    said = "ETH 到 1900 美元提醒我"
    unproven = dict(price=1900, direction="above", quote="1900 美元")
    draft = apply(None, said, "new", "alert", symbols=ETH_ONLY, trigger=unproven).draft
    trigger = draft["terms"]["trigger"]["value"]
    assert trigger["direction"] is None and trigger["unsure"]
    assert task_state.missing(draft) == ["direction"]
    cited = unproven | dict(direction_quote="到")
    draft = apply(None, said, "new", "alert", symbols=ETH_ONLY, trigger=cited).draft
    assert draft["terms"]["trigger"]["value"]["direction"] == "above"


ETH_ONLY = [dict(ticker="ETH", quote="ETH")]


@pytest.mark.parametrize(
    "trigger,price",
    [
        # 00: an empty price quote, with the direction's words stating both.
        (dict(price=1900, direction="below", direction_quote="跌破 1900 美元"), "1900"),
        # The direction's words still pass every check: a number not in them, or
        # another unit beside it, proves nothing.
        (dict(price=1800, direction="below", direction_quote="跌破 1900 美元"), None),
        (dict(price=1900, direction="below", direction_quote="不在原话 1900"), None),
    ],
)
def test_a_trigger_price_may_be_proven_by_its_direction_words(trigger, price):
    said = "ETH 跌破 1900 美元提醒我"
    draft = apply(None, said, "new", "alert", symbols=ETH_ONLY, trigger=trigger).draft
    kept = draft["terms"].get("trigger")
    assert (kept and kept["value"]["price"]) == price
    shares = dict(price=1900, direction="below", direction_quote="跌破 1900 股")
    said = "ETH 跌破 1900 股提醒我"
    draft = apply(None, said, "new", "alert", symbols=ETH_ONLY, trigger=shares).draft
    assert "trigger" not in draft["terms"]


def test_naming_an_asset_or_search_alone_points_at_a_task():
    """04: "ETH 那条先停一停" names a task; it sets none up. Terms of another kind
    of task are not part of it."""
    eth = dict(symbols=ETH_ONLY)
    assert task_state.names_only(reading("defer", "alert", **eth))
    assert task_state.names_only(reading("defer", "news", **eth))
    level = dict(price=2000, direction_quote="", quote="2000")
    assert not task_state.names_only(reading("defer", "alert", trigger=level, **eth))
    assert not task_state.names_only(
        Reading.model_validate(
            dict(act="defer", task="alert", market="unstated", clear=["trigger"])
        )
    )


@pytest.mark.parametrize(
    "said,ticker,quote,other",
    [
        ("BTC 那条先停一停", "BTC", "BTC", False),
        ("先停一停", None, None, False),  # Names none: the pending one.
        ("ETH 那条先停一停", "ETH", "ETH", True),  # Another asset.
        ("ETH 那条先停一停", "BTC", "ETH", True),  # Not borne out by the words.
        ("ETH 那条先停一停", "BTC", "BTC", True),  # Not in the words at all.
    ],
)
def test_a_pending_draft_is_meant_only_by_its_own_checked_asset(
    said, ticker, quote, other
):
    pending = dict(kind="alert", terms=dict(symbols=dict(value=[dict(ticker="BTC")])))
    terms = dict(symbols=[dict(ticker=ticker, quote=quote)]) if ticker else {}
    found = task_state.names_other(reading("cancel", "alert", **terms), pending, said)
    assert found is other
    query = ticker or "BTC"
    news = dict(kind="news", terms=dict(search=dict(value=dict(query="BTC"))))
    searched = dict(search=dict(query=query, quote=quote)) if ticker else {}
    found = task_state.names_other(reading("defer", "news", **searched), news, said)
    assert found is other


@pytest.mark.parametrize(
    "said,term,ok",
    [
        (
            "Hacker News 上找 ETH 新闻",
            dict(search=dict(query="ETH", quote="ETH")),
            True,
        ),
        (
            "Hacker News 上找 BTC 新闻",
            dict(search=dict(query="ETH", quote="BTC")),
            False,
        ),
        ("每天八点半", dict(daily=dict(at="08:30", quote="每天八点半")), True),
        (
            "纽约时间每天 8:30",
            dict(daily=dict(at="08:30", zone="America/New_York", quote="每天 8:30")),
            True,
        ),
        ("search hourly", dict(cadence=dict(seconds=3600, quote="hourly")), True),
        ("once an hour", dict(cadence=dict(seconds=3600, quote="once an hour")), True),
    ],
)
def test_more_news_terms_against_the_users_words(said, term, ok):
    outcome = apply(None, said, "new", "news", **term)
    (name,) = term
    assert (name in outcome.draft["terms"]) is ok


def test_a_named_zone_is_the_searchs_zone():
    from app.contracts import Action

    said = "纽约时间每天 8:30 在 Hacker News 上找 ETH"
    terms = dict(
        search=dict(query="ETH", quote="ETH"),
        source=dict(name="Hacker News", quote="Hacker News"),
        daily=dict(at="08:30", zone="America/New_York", quote="每天 8:30"),
    )
    draft = apply(None, said, "new", "news", **terms).draft
    base = dict(kind="task", query="ETH", source="Hacker News", dailyAt="08:30")
    assert task_state.news_mismatch(draft, Action(**base)) == ["daily"]
    there = Action(**base, zone="America/New_York")
    assert task_state.news_mismatch(draft, there) == []
    assert "America/New_York" in task_text.recap(draft, True)


def marked(draft, said, act, task, field, clear=(), **terms):
    """A reading with the required market field set (INT-02 S3a.1)."""
    reading = Reading.model_validate(
        dict(act=act, task=task, market=field, clear=list(clear), terms=terms)
    )
    return task_state.apply(draft, reading, said, said).draft


def test_spot_in_the_market_field_alone_holds_until_a_quoted_perp():
    said = "ETH 现货跌到 1900 美元就买 25 美元"
    terms = dict(
        symbols=[dict(ticker="ETH", quote="ETH")],
        trigger=dict(
            price=1900, direction="below", direction_quote="跌到", quote="1900 美元"
        ),
        trade=dict(side="buy", quote="买"),
        amount=dict(value=25, unit="usd", quote="25 美元"),
    )
    # The term was left out; the required field still says spot.
    order = marked(None, said, "new", "tracking", "spot", **terms) | {"id": 1}
    assert order["terms"]["market"]["value"] == {"kind": "spot"}
    assert task_state.blocked(order) == "spot_market"
    more = dict(amount=dict(value=25, unit="usd", quote="25美元"))
    for market, clear in (("unstated", ["market"]), ("perp", []), ("unstated", [])):
        later = marked(
            order, "仅补 25美元", "update", "tracking", market, clear, **more
        )
        assert task_state.blocked(later) == "spot_market", (market, clear)
    # A quoted perp term is the user's own change of market.
    perp = dict(market=dict(kind="perp", quote="永续"))
    changed = marked(order, "改成永续", "update", "tracking", "perp", **perp)
    assert changed["terms"]["market"]["value"]["kind"] == "perp"
    assert task_state.blocked(changed) is None
    # A field of spot beside a quoted perp term is spot.
    both = marked(order, "改成永续", "update", "tracking", "spot", **perp)
    assert task_state.blocked(both) == "spot_market"


@pytest.mark.parametrize(
    "ticker,listed,reason",
    [
        ("NVDA", False, "perp_symbol"),
        ("NVDA", None, "market_lookup"),
        ("NVDA", True, None),
        ("xyz:NVDA", None, None),
    ],
)
def test_a_stated_perp_is_never_watched_on_a_stock_quote(ticker, listed, reason):
    said = f"只盯 {ticker} 永续，跌到 190 美元就通知我"
    alert = dict(
        symbols=[dict(ticker=ticker, quote=ticker)],
        trigger=dict(
            price=190, direction="below", direction_quote="跌到", quote="190 美元"
        ),
    )
    for market, term in (("perp", {}), ("unstated", dict(kind="perp", quote="永续"))):
        extra = dict(market=term) if term else {}
        draft = marked(None, said, "new", "alert", market, **alert, **extra)
        symbol = draft["terms"]["symbols"]["value"][0] | {"listed": listed}
        draft["terms"]["symbols"]["value"] = [symbol]
        assert task_state.blocked(draft) == reason
        if reason:
            assert task_text.blocked(draft, reason, True).startswith("尚未创建")
    # A spot request whose lookup failed is refused as if the coin were listed.
    spot = marked(None, said, "new", "alert", "spot", **alert)
    spot["terms"]["symbols"]["value"][0]["listed"] = None
    assert task_state.blocked(spot) == "spot_market"


def test_a_failed_market_lookup_is_not_a_listing(monkeypatch):
    from app.conversation import tasks
    from app.market import markets

    def down(ticker):
        raise TimeoutError

    monkeypatch.setattr(markets, "venue", down)
    draft = marked(
        None,
        "NVDA 跌到 190 提醒我",
        "new",
        "alert",
        "unstated",
        symbols=[dict(ticker="NVDA", quote="NVDA")],
    )
    (symbol,) = tasks.listed(draft)["terms"]["symbols"]["value"]
    assert symbol["listed"] is None


@pytest.mark.parametrize(
    "ticker,quote,said,ok",
    [
        ("xyz:NVDA", "NVDA", "只盯 abc:NVDA，跌到 190 提醒我", False),
        ("abc:NVDA", "NVDA", "只盯 abc:NVDA，跌到 190 提醒我", True),
        ("ETH", "ETH 换为 xyz:NVDA", "ETH 换为 xyz:NVDA，价格改成 190", False),
        ("xyz:NVDA", "ETH 换为 xyz:NVDA", "ETH 换为 xyz:NVDA，价格改成 190", True),
        ("xyz:NVDA", "NVDA", "NVDA 永续跌到 190 提醒我", True),
        ("ETH", "ETH", "Buy ETH spot", True),
    ],
)
def test_a_quote_inside_a_longer_code_names_that_code(ticker, quote, said, ok):
    assert task_state.named_as(ticker, quote, said) is ok


def test_the_recap_names_the_testnet_perp_when_no_market_was_stated():
    said = "ETH 跌到 1900 美元就买 25 美元"
    terms = dict(
        symbols=[dict(ticker="ETH", quote="ETH")],
        trigger=dict(
            price=1900, direction="below", direction_quote="跌到", quote="1900 美元"
        ),
    )
    order = marked(None, said, "new", "tracking", "unstated", **terms)
    assert "市场：Hyperliquid Testnet 永续" in task_text.recap(order, True)
    alert = marked(None, said, "new", "alert", "unstated", **terms)
    stock = alert["terms"]["symbols"]["value"][0] | {"listed": False}
    alert["terms"]["symbols"]["value"] = [stock]
    assert "永续" not in task_text.recap(alert, True)
