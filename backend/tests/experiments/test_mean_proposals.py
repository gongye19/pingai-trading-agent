"""Preflight for model proposals, including both sides of a moving-average rule."""

import asyncio

import pytest
from pydantic import ValidationError

from app.contracts import Plan
from app.conversation import agent, task_text
from app.experiments.proposal import StrategyProposal
from app.experiments.sandbox import InvalidSignal, monty_signal
from tests.support.models import bars, call, feed, plan, python_plan, returns, use
from tests.support.readings import CONFIRM, read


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


# GOOGL, 90 days, 3% under the 10-session mean, $100 a buy, $10,000, never sold.
MEAN = "GOOGL 回测过去90天，收盘低于10日均价3%就买100美元，本金10000美元，买入后不卖出"
MEAN_TERMS = dict(
    symbols=[dict(ticker="GOOGL", quote="GOOGL")],
    window=dict(days=90, quote="回测过去90天"),
    side=dict(side="long", quote="就买"),
    entry=dict(rule="收盘低于均价3%", direction="drops", pct=3, quote="均价3%"),
    amount=dict(value=100, unit="usd", quote="买100美元"),
    capital=dict(usd=10000, quote="本金10000美元"),
    hold=dict(to_end=True, quote="买入后不卖出"),
)


def mean(**basis):
    terms = MEAN_TERMS | dict(
        basis=dict(kind="sma", sessions=10, quote="10日均价") | basis
    )
    return {"act": "new", "task": "strategy", "terms": terms}


def test_agent_starts_once_without_generating_a_script(monkeypatch):
    started = []
    monkeypatch.setattr(agent.market_data, "series", feed(bars))
    monkeypatch.setattr(
        agent.work, "add", lambda *args: started.append(args[2]) or {"id": "exp-1"}
    )
    monkeypatch.setattr(agent.work, "change", lambda *args: None)
    read(monkeypatch, mean(include_today=True), CONFIRM)
    use(monkeypatch, "收到。")
    first = asyncio.run(agent.ask(MEAN + "，均价含当天", [], owner="u", session="s"))
    assert first.answer.startswith("请确认回测条款") and not started
    args = proposal().model_dump(exclude_unset=True, exclude={"code", "checks"})
    seen = use(monkeypatch, call("propose_strategy", plan=args), "已开始。")
    d = asyncio.run(agent.ask("确认", [(MEAN, first.answer)], owner="u", session="s"))
    assert d.plan_id == "exp-1" and len(seen) == 2
    assert returns(seen)[0]["status"] == "backtest_running_in_experiments"
    assert started == [proposal().materialize().model_dump()]


def test_self_test_diagnostics_do_not_log_prices_or_code(monkeypatch, caplog):
    question = (
        "GOOGL 收盘比前一天低3%就买，每笔100美元，本金1000美元，持有2天，回测过去45天"
    )
    terms = dict(
        symbols=[dict(ticker="GOOGL", quote="GOOGL")],
        window=dict(days=45, quote="回测过去45天"),
        side=dict(side="long", quote="就买"),
        entry=dict(rule="收盘比前一天低3%", quote="收盘比前一天低3%"),
        amount=dict(value=100, unit="usd", quote="每笔100美元"),
        capital=dict(usd=1000, quote="本金1000美元"),
        hold=dict(sessions=2, quote="持有2天"),
    )
    read(monkeypatch, {"act": "new", "task": "strategy", "terms": terms})
    wrong = python_plan().model_dump()
    wrong["checks"][0]["closes"] = [98765, 98765]
    seen = use(monkeypatch, call("propose_strategy", plan=wrong), "请确认规则。")
    d = asyncio.run(agent.ask(question, [], owner="u", session="s"))
    assert not d.plan_id and "reason=self_test" in caplog.text
    assert "98765" not in caplog.text and "signal(closes)" not in caplog.text
    assert "expected True, got False" in str(returns(seen)[0])


@pytest.mark.parametrize("tool", [False, True])
def test_clarify_mean_and_holding_in_one_question(monkeypatch, tool):
    question = "10 日均价要包含当天的收盘价吗？"
    read(monkeypatch, mean())
    answer = (
        call("ask_details", intent="strategy", question=question) if tool else question
    )
    seen = use(monkeypatch, answer, answer)
    d = asyncio.run(agent.ask(MEAN, [], owner="u", session="s"))
    assert not d.plan_id and len(seen) == 1
    # The model's own question stands; plain text gives way to the server's state.
    if tool:
        assert d.answer == question
    else:
        assert d.answer.startswith("尚未开始。已记录：标的 GOOGL")
        assert d.answer.endswith("还缺：基准价。")


@pytest.mark.parametrize("today,word", [(False, "不包含当天"), (True, "包含当天")])
def test_explicit_inclusion_agrees_with_basis(today, word):
    condition = f"收盘价低于10个交易日收盘均价3%（{word}）"
    proposal(today=today, condition=condition).materialize()
    with pytest.raises(InvalidSignal):
        proposal(today=not today, condition=condition).materialize()


@pytest.mark.parametrize(
    "question",
    [
        "相对过去10天均价，买入后不卖出。初始资金10000吧",
        "相对过去10天收盘均价，持有到期末。",
        "每笔买入后一直持有，初始资金10000吧",
        "本金一万美元，买完就放着",
        "每笔持有5天，初始资金10000",
        "Hold each purchase indefinitely, starting with $10000",
    ],
)
def test_no_early_start_while_clarifying_the_holding_rule(monkeypatch, question):
    # Without a valid reading of this message, an attempted start starts nothing.
    seen = use(
        monkeypatch, call("propose_strategy", plan=plan(days=90).model_dump()), "收到。"
    )
    d = asyncio.run(
        agent.ask(
            question, [("GOOGL 回测过去90天", "基准是什么？")], owner="u", session="s"
        )
    )
    assert not d.plan_id
    assert returns(seen)[0]["error"] == "clarification_required"
    # A refused start is not offered again in the same reply.
    assert "propose_strategy" not in seen.offered[1]
    assert d.answer == task_text.pick(task_text.UNREAD, question.isascii() is False)


@pytest.mark.parametrize(
    "answer,kind,label",
    [
        ("相对前一交易日收盘价。", "previous_close", "较前收"),
        ("前一日收盘价", "previous_close", "较前收"),
        ("当日开盘价", "session_open", "较当日开盘"),
    ],
)
def test_selecting_basis_is_a_clarification_not_a_manual_calculation(
    monkeypatch, answer, kind, label
):
    terms = {k: v for k, v in MEAN_TERMS.items()}
    read(
        monkeypatch,
        {"act": "new", "task": "strategy", "terms": terms},
        {
            "act": "update",
            "task": "strategy",
            "terms": {"basis": dict(kind=kind, quote=answer)},
        },
    )
    use(monkeypatch, "从哪个价格算起？")
    first = asyncio.run(agent.ask(MEAN, [], owner="u", session="s"))
    assert first.answer.endswith("还缺：基准价。")
    use(monkeypatch, "确认回测过去90天，按所选基准下跌3%买入100美元，每笔一直持有吗？")
    d = asyncio.run(agent.ask(answer, [(MEAN, first.answer)], owner="u", session="s"))
    # The server writes the one confirmation question from the stored draft.
    assert d.answer.startswith("请确认回测条款") and f"{label}跌 3% 时买入" in d.answer
    assert not d.plan_id and not d.actions
    # A separate research question still has its tools.
    seen = use(monkeypatch, "查询价格。")
    history = [(MEAN, first.answer), (answer, d.answer)]
    asyncio.run(agent.ask("前一交易日收盘价是多少？", history, owner="u", session="s"))
    assert "price_history" in seen.offered[0]
