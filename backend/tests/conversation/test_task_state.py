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
    return Reading.model_validate(dict(act=act, task=task, terms=terms))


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
            dict(act="new", task="idea", terms=terms)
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
            Reading.model_validate(dict(act="new", task="idea", terms=bad))


def reply(*parts, finish="tool_call"):
    seen = []

    def respond(messages, info):
        seen.append(messages)
        return ModelResponse(parts=list(parts), finish_reason=finish)

    return FunctionModel(respond), seen


GOOD = '{"act":"new","task":"idea","terms":{"window":{"days":90,"quote":"90天"}}}'


@pytest.mark.parametrize(
    "parts,finish,ok",
    [
        ([ToolCallPart("reading", GOOD)], "tool_call", True),
        ([ToolCallPart("reading", GOOD)], "stop", True),
        ([ToolCallPart("reading", GOOD)], None, False),
        ([ToolCallPart("reading", GOOD)], "length", False),
        ([ToolCallPart("reading", GOOD)], "content_filter", False),
        (
            [ToolCallPart("reading", '{"act":"cancel","act":"new","task":"idea"}')],
            "tool_call",
            False,
        ),
        (
            [
                ToolCallPart(
                    "reading",
                    '{"act":"new","task":"idea","terms":{"window":{"days":9,"days":90,"quote":"90天"}}}',
                )
            ],
            "tool_call",
            False,
        ),
        (
            [
                ToolCallPart("reading", GOOD),
                ToolCallPart("reading", '{"act":"cancel","task":"idea"}'),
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
