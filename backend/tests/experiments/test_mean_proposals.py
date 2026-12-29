"""Preflight for model proposals, including both sides of a moving-average rule."""

import asyncio

import pytest
from pydantic import ValidationError

from app.contracts import Plan
from app.conversation import agent
from app.experiments.proposal import StrategyProposal
from app.experiments.sandbox import InvalidSignal, monty_signal
from tests.support.models import bars, call, feed, plan, python_plan, returns, use


def proposal(n=10, today=True, **changes):
    spec = plan(days=90, hold=90, capital=10000).model_dump()
    spec.update(
        basis=dict(sessions=n, include_today=today), condition=f"收盘低于{n}日均价3%"
    )
    return StrategyProposal.model_validate(spec | changes)


@pytest.mark.parametrize("today,expected", [(True, False), (False, True)])
def test_at_97_today_changes_the_mean(today, expected):
    compiled = proposal(today=today).materialize()
    assert type(compiled) is Plan and compiled.mode == "python"
    assert Plan.model_validate_json(compiled.model_dump_json()) == compiled
    with monty_signal(compiled) as run:
        assert run([100] * 10 + [97]) is expected
        assert run([100] * 10 + [96.5])
        assert not run([100] * 10 + [97.5])
        assert not run([100] * (8 if today else 9) + [90])


@pytest.mark.parametrize("n,today", [(2, True), (3, False), (99, False), (100, True)])
@pytest.mark.parametrize("direction", ["rises", "drops"])
def test_decimal_percentage_and_period_limits(n, today, direction):
    p = proposal(
        n,
        today,
        direction=direction,
        pct=3.25,
        condition=f"{direction} 3.25% vs {n}-day mean",
    ).materialize()
    with monty_signal(p) as run:
        assert run([100] * 99 + [110 if direction == "rises" else 90])
        assert not run([100] * 100)


@pytest.mark.parametrize(
    "condition",
    [
        "低于20日均价3%",
        "低于10日均价4%",
        "高于10日均价3%",
        "低于10日均价3%（不含当日）",
        "连续2天低于10日均价3%",
        "3% below the 10-day EMA",
        "低于10日均价3%和5%",
    ],
)
def test_never_silently_simplify_conflicting_rule(condition):
    with pytest.raises(InvalidSignal):
        proposal(condition=condition).materialize()


def test_require_explicit_inputs_and_no_script_override():
    with pytest.raises(InvalidSignal):
        proposal(100, False).materialize()
    with pytest.raises(ValidationError):
        proposal(code="def signal(closes): return True")
    for basis in (
        {"sessions": 10},
        {"sessions": True, "include_today": True},
        {"sessions": 2, "include_today": "yes"},
    ):
        with pytest.raises(ValidationError):
            proposal(basis=basis)


def test_agent_starts_once_without_generating_a_script(monkeypatch):
    started = []
    monkeypatch.setattr(agent.market_data, "series", feed(bars))
    monkeypatch.setattr(
        agent.work, "add", lambda *args: started.append(args[2]) or {"id": "exp-1"}
    )
    monkeypatch.setattr(agent.work, "change", lambda *args: None)
    args = proposal().model_dump(exclude_unset=True, exclude={"code", "checks"})
    seen = use(
        monkeypatch,
        call("propose_strategy", plan=args, window_quote="确认"),
        "已开始。",
    )
    d = asyncio.run(
        agent.ask(
            "确认",
            [
                ("GOOGL 回测过去90天", "基准是什么？"),
                (
                    "过去10天均价，不卖出",
                    "确认回测过去 90 天，每笔持有 90 个交易日到期末吗？",
                ),
            ],
            owner="u",
            session="s",
        )
    )
    assert d.plan_id == "exp-1" and len(seen) == 2
    assert returns(seen)[0]["status"] == "backtest_running_in_experiments"
    assert started == [proposal().materialize().model_dump()]


def test_self_test_diagnostics_do_not_log_prices_or_code(monkeypatch, caplog):
    wrong = python_plan().model_dump()
    wrong["checks"][0]["closes"] = [98765, 98765]
    seen = use(monkeypatch, call("propose_strategy", plan=wrong), "请确认规则。")
    d = asyncio.run(agent.ask("回测过去45天", [], owner="u", session="s"))
    assert not d.plan_id and "reason=self_test" in caplog.text
    assert "98765" not in caplog.text and "signal(closes)" not in caplog.text
    assert "expected True, got False" in str(returns(seen)[0])


@pytest.mark.parametrize("tool", [False, True])
def test_clarify_mean_and_holding_in_one_question(monkeypatch, tool):
    ambiguous = (
        "回测过去90天，持有到期末。均价默认不含当天。"
        "确认按这个方式回测吗？另外均价是否要包含当天？"
    )
    offer = (
        "确认回测过去 90 天，10 日均价包含当日收盘价，每笔持有 90 个交易日到期末吗？"
    )

    def answer(question):
        return (
            call("ask_details", intent="strategy", question=question)
            if tool
            else question
        )

    seen = use(monkeypatch, answer(ambiguous), answer(offer))
    d = asyncio.run(
        agent.ask(
            "相对过去10天均价，买入后不卖出。初始资金10000吧",
            [("GOOGL 回测过去90天", "基准是什么？")],
            owner="u",
            session="s",
        )
    )
    assert len(seen) == 2 and d.answer == offer and not d.plan_id
    assert all("propose_strategy" not in available for available in seen.offered)
    d.question = "确认"
    d.window_offer = d.answer
    assert agent.chosen_window(d, 90, "确认", hold_to_end=True)
    assert not agent.chosen_window(d, 10, "确认", hold_to_end=True)


@pytest.mark.parametrize("today,word", [(False, "不包含当天"), (True, "包含当天")])
def test_explicit_inclusion_agrees_with_basis(today, word):
    condition = f"收盘价低于10个交易日收盘均价3%（{word}）"
    proposal(today=today, condition=condition).materialize()
    with pytest.raises(InvalidSignal):
        proposal(today=not today, condition=condition).materialize()


@pytest.mark.parametrize(
    "question,available",
    [
        ("相对过去10天均价，买入后不卖出。初始资金10000吧", False),
        ("相对过去10天收盘均价，持有到期末。", False),
        ("每笔买入后一直持有，初始资金10000吧", False),
        ("本金一万美元，买完就放着", False),
        ("每笔持有5天，初始资金10000", False),
        ("Hold each purchase indefinitely, starting with $10000", False),
        ("每笔买入后一直持有，改成过去60天回测", True),
        ("相对10日均价，不卖出，回测过去90天", True),
        ("确认", True),
    ],
)
def test_no_early_start_while_clarifying_the_holding_rule(
    monkeypatch, question, available
):
    seen = use(monkeypatch, "请确认方案。")
    d = asyncio.run(
        agent.ask(
            question, [("GOOGL 回测过去90天", "基准是什么？")], owner="u", session="s"
        )
    )
    assert not d.plan_id
    assert ("propose_strategy" in seen.offered[0]) is available
    assert d.answer == "请确认方案。"


@pytest.mark.parametrize(
    "answer", ["相对前一交易日收盘价。", "前一日收盘价", "当日开盘价"]
)
def test_selecting_basis_is_a_clarification_not_a_manual_calculation(
    monkeypatch, answer
):
    history = [
        ("过去90天GOOGL跌3%买100美元，测试这个策略", "持有多久？"),
        (
            "每笔买入后一直持有，初始资金10000吧",
            "回测过去90天。从哪个价格算起？前一日收盘价还是当日开盘价？",
        ),
    ]
    recap = "确认回测过去90天，按所选基准下跌3%买入100美元，每笔一直持有吗？"
    seen = use(monkeypatch, recap)
    d = asyncio.run(agent.ask(answer, history, owner="u", session="s"))
    assert d.answer == recap and not d.plan_id and not d.actions
    assert not seen.offered[0]
    # A separate research question still has its tools.
    seen = use(monkeypatch, "查询价格。")
    asyncio.run(agent.ask("前一交易日收盘价是多少？", history, owner="u", session="s"))
    assert "price_history" in seen.offered[0]
