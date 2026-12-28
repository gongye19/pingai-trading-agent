"""The model decides what a message asks for. A conditional order or a strategy that
still misses details goes through ask_details, whose questions and form the server
writes; nothing is routed by wording before the model, and nothing is created."""

import asyncio
from decimal import Decimal

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from app.conversation import agent, tracking
from app.market import markets
from tests.support.models import call, returns, use

STRATEGY = "帮我创建一个策略 nvidia每跌3% 就买一张合约"
ONE_OFF = "英伟达到200就买一张合约 五倍杠杆"
WRITES = {"prepare_action", "propose_strategy", "validate_idea", "suggest_memory"}
# Wordings the old router answered with fixed questions before any model call.
CONDITIONAL = [
    ONE_OFF,
    "帮我跟踪xyz:NVDA 合约价格到200就买",
    "帮我翻译成英文：“帮我跟踪xyz:NVDA 合约价格到200就买”。只要译文。",
    "不要替我下单。如果 xyz:NVDA 合约价格到200就买15美元，"
    "这种想法的风险是什么？只解释。",
    "他说“xyz:NVDA 到200就买一张”，你怎么看？",
    "假如 xyz:NVDA 跌到200就买一张，会怎样？",
]
ASKED = dict(
    intent="conditional_order",
    symbol="xyz:NVDA",
    side="buy",
    threshold=200,
    contracts=1,
    leverage=5,
)
ORDER_ALERT = dict(
    kind="alert",
    symbol="xyz:NVDA",
    side="buy",
    usd=100,
    threshold=180,
    direction="below",
    lasts="7d",
)


@pytest.fixture(autouse=True)
def listed(monkeypatch):
    monkeypatch.setattr(
        markets, "venue", lambda c: {"coin": c} if c in ("xyz:NVDA", "ETH") else None
    )
    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal("212.9"))


def written(monkeypatch):
    created = []
    monkeypatch.setattr(
        agent.tools, "dispatch", lambda *a, **k: created.append(a) or {"id": "x"}
    )
    monkeypatch.setattr(
        agent.work, "add", lambda *a, **k: created.append(a) or {"id": "x"}
    )
    monkeypatch.setattr(
        agent.work, "start_idea", lambda *a, **k: created.append(a) or ({}, False)
    )
    return created


def ask(question, history=()):
    return asyncio.run(agent.ask(question, list(history), owner="u", session="s"))


@pytest.mark.parametrize("question", CONDITIONAL)
def test_order_wording_goes_to_the_model_which_may_just_answer(monkeypatch, question):
    created = written(monkeypatch)
    seen = use(monkeypatch, "只回答，不操作。")
    deps = ask(question)
    assert len(seen) == 1 and WRITES <= seen.offered[0]
    assert deps.answer == "只回答，不操作。" and deps.form is None
    assert not created and not deps.actions and deps.approval is None


def test_ask_details_conditional_order_asks_only_the_rest_with_a_form(monkeypatch):
    created = written(monkeypatch)
    seen = use(monkeypatch, call("ask_details", **ASKED), "should not run")
    deps = ask(ONE_OFF)
    assert len(seen) == 1 and deps.asked
    assert deps.answer.startswith(tracking.ZH)
    for kept in ("买入", "1 张", "200 美元", "5 倍杠杆", "现为 212.9"):
        assert kept in deps.answer
    assert "尚未创建任务、调整杠杆或下单" in deps.answer
    form = deps.form
    assert (form["symbol"], form["side"], form["threshold"]) == ("xyz:NVDA", "buy", 200)
    assert form["direction"] == "below" and form["leverage"] == 5
    assert "expiry" in form["missing"] and "margin" in form["missing"]
    assert not created and not deps.actions and deps.approval is None


def test_ask_details_without_an_exact_market_asks_for_it_and_shows_no_form(
    monkeypatch,
):
    use(monkeypatch, call("ask_details", **(ASKED | {"symbol": "NVDA"})))
    deps = ask(ONE_OFF)
    assert "Hyperliquid Testnet 永续合约的准确代码" in deps.answer and deps.form is None


def test_ask_details_with_every_term_sends_the_model_to_prepare_action(monkeypatch):
    whole = ASKED | dict(quantity="1", cross=False, lasts="24h", interval=60)
    seen = use(monkeypatch, call("ask_details", **whole), "好的。")
    deps = ask(ONE_OFF)
    assert len(seen) == 2 and not deps.asked and deps.form is None
    assert "Call prepare_action kind alert" in str(seen[-1][-1])


def test_ask_details_strategy_returns_the_models_question_and_creates_nothing(
    monkeypatch,
):
    created = written(monkeypatch)
    question = "每跌3%买一张，保持一张一次：从哪个价格开始算跌幅？最多加几次？"
    seen = use(monkeypatch, call("ask_details", intent="strategy", question=question))
    deps = ask(STRATEGY)
    assert len(seen) == 1 and deps.answer == question and deps.form is None
    assert not created and not deps.actions and deps.plan is None


def test_strategy_ask_details_needs_its_question(monkeypatch):
    seen = use(monkeypatch, call("ask_details", intent="strategy"), "先确认条件。")
    assert ask(STRATEGY).answer == "先确认条件。" and len(seen) == 2


@pytest.mark.parametrize(
    "question",
    [STRATEGY, "nvidia每跌3%就买一张合约", "buy one NVDA contract for every 3% drop"],
)
def test_a_repeated_rule_proposed_as_one_order_is_still_refused(monkeypatch, question):
    created = written(monkeypatch)
    seen = use(monkeypatch, call("prepare_action", action=ORDER_ALERT), "先确认条件。")
    deps = ask(question)
    (refused,) = returns(seen)
    assert refused["error"] == "policy_blocked" and "Strategy" in refused["detail"]
    assert not created and not deps.actions and deps.approval is None


def test_a_repeated_rule_in_recent_turns_also_refuses_one_order(monkeypatch):
    created = written(monkeypatch)
    seen = use(monkeypatch, call("prepare_action", action=ORDER_ALERT), "好的。")
    ask("xyz:NVDA，回看一年", [(STRATEGY, "从哪个价格开始算跌幅？")])
    assert "Strategy" in returns(seen)[0]["detail"] and not created


@pytest.mark.parametrize("first", ["prepare_action", "ask_details"])
def test_a_write_beside_ask_details_creates_nothing(monkeypatch, first):
    created = written(monkeypatch)
    pair = [
        call("prepare_action", action=ORDER_ALERT | {"side": None, "usd": None}),
        call("ask_details", **ASKED),
    ]
    use(monkeypatch, pair if first == "prepare_action" else pair[::-1], "x")
    deps = ask(ONE_OFF)
    assert deps.asked and deps.answer.startswith(tracking.ZH)
    assert not created and not deps.actions and deps.approval is None


def test_ask_details_after_something_was_created_is_refused(monkeypatch):
    written(monkeypatch)
    signal = dict(
        kind="alert", symbol="xyz:NVDA", threshold=180, direction="below", lasts="7d"
    )
    seen = use(
        monkeypatch,
        call("prepare_action", action=signal),
        call("ask_details", **ASKED),
        "已创建提醒。",
    )
    deps = ask("xyz:NVDA 跌到180提醒我，有效7天")
    assert not deps.asked and deps.form is None and len(seen) == 3
    assert "Something was created" in str(seen[-1][-1])


@pytest.mark.parametrize(
    "question",
    [
        "把「现在立即买入20美元ETH」翻译成英文",
        "他告诉我“现在立即买入20美元ETH”，这是什么意思？",
    ],
)
def test_quoted_words_never_count_as_the_users_order(monkeypatch, question):
    created = written(monkeypatch)
    order = dict(kind="order", symbol="ETH", side="buy", usd=20)
    seen = use(monkeypatch, call("prepare_action", action=order), "译文如下。")
    deps = ask(question)
    (refused,) = returns(seen)
    assert refused["error"] == "policy_blocked"
    assert not created and not deps.actions and deps.approval is None


def test_explanations_get_no_ask_details(monkeypatch):
    seen = use(monkeypatch, call("ask_details", **ASKED), "这是在解释。")
    deps = ask("为什么条件单要设有效期？")
    assert deps.answer == "这是在解释。" and not deps.asked and len(seen) == 2


def test_research_only_hosts_answer_ask_details_with_the_notice(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    use(monkeypatch, call("ask_details", **ASKED))
    deps = ask(ONE_OFF)
    assert deps.answer.startswith("本环境仅供研究") and deps.form is None


def test_prompt_routes_by_meaning_and_keeps_repetition_and_size():
    note = " ".join(agent.PROMPT.split())
    for phrase in (
        "never a one-off Tracking order",
        "never swap in a fixed trigger price or a dollar amount",
        "call ask_details intent conditional_order with only the terms the user stated",
        "call ask_details intent strategy",
        "Decide from what the user means, not from words",
        "translating, quoting someone",
        "stays from the last buy price, never the first",
        "never ask for capital or a dollar amount when a size is given",
        "The question never says anything will be executed, started or run",
        "is prepare_action kind alert, symbol ETH, basis utc_open, threshold 3",
        "Never turn a percent into a price",
    ):
        assert phrase in note


def writer(monkeypatch):
    got = []

    def respond(messages, info):
        got.append(
            (
                {t.name for t in info.function_tools},
                info.model_settings["extra_body"]["thinking"]["type"],
            )
        )
        return ModelResponse(parts=[TextPart("缺两项：基准价和最多加几次？")])

    on = {"extra_body": {"thinking": {"type": "enabled"}}}
    model = agent.Writer(FunctionModel(respond))
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model, on))
    return got


def test_a_strategy_turn_is_an_ordinary_model_turn(monkeypatch):
    got = writer(monkeypatch)
    deps = ask(STRATEGY)
    ((offered, thinking),) = got
    assert WRITES <= offered and "price_history" in offered and thinking == "enabled"
    assert deps.answer == "缺两项：基准价和最多加几次？"


PERCENT = "If ETH drops 3% today, buy $100 of it."


@pytest.mark.parametrize(
    "change",
    [dict(threshold=3), dict(threshold=1940), dict(usd=3), dict(threshold=None)],
)
def test_a_percentage_is_never_a_price_or_an_amount(monkeypatch, change):
    created = written(monkeypatch)
    terms = dict(symbol="ETH", side="buy", usd=100) | change
    asks = call("ask_details", intent="conditional_order", **terms)
    seen = use(monkeypatch, asks, "请说明是相对今天开盘跌 3% 吗？")
    deps = ask(PERCENT)
    # The model is told to use the percent-from-open alert, and nothing is asked.
    assert "basis utc_open" in str(seen[-1][-1]) and not deps.asked
    assert deps.form is None and not created


def test_an_alert_priced_at_a_percentage_is_refused(monkeypatch):
    created = written(monkeypatch)
    alert = dict(
        kind="alert", symbol="ETH", side="buy", usd=100, direction="below", threshold=3
    )
    seen = use(monkeypatch, call("prepare_action", action=alert), "好的。")
    deps = ask(PERCENT)
    (refusal,) = returns(seen)
    assert refusal["error"] == "clarification_required"
    assert "basis utc_open" in refusal["detail"]
    assert not created and not deps.actions and deps.approval is None


@pytest.mark.parametrize(
    "value,texts,expected",
    [
        (3, ["If ETH drops 3% today, buy $100"], True),
        (1940, ["If ETH drops 3% today, buy $100"], True),
        (100, ["If ETH drops 3% today, buy $100"], False),
        (3, ["跌3%到3美元"], False),
        (1900, ["drops to 1900"], False),
        (1900, ["drops to $1,900, then 3% more"], False),
        (None, ["3%"], False),
        ("2.5", ["涨 2.5 ％"], True),
        (3, ["If ETH drops 3 percent today, buy $100"], True),
        (3, ["If ETH drops 3 pct today, buy $100"], True),
        (3, ["If ETH drops 3 per cent today, buy $100"], True),
        (1940, ["ETH 跌百分之三就买 100 美元"], True),
        (100, ["ETH 跌百分之三就买 100 美元"], False),
    ],
)
def test_converted(value, texts, expected):
    assert tracking.converted(value, texts) is expected


def test_a_price_equal_to_a_stated_percentage_is_that_percentage():
    texts = [EN.replace("$100", "$3")]
    assert tracking.converted(3, texts, price=True)
    assert not tracking.converted(3, texts)  # As the amount, $3 is what they wrote.


EN = "If ETH drops 3% today, buy $100 of it."
ZH = "ETH 今天跌百分之三就买 100 美元"


@pytest.mark.parametrize(
    "texts,basis,threshold,usd,expected",
    [
        ([EN], "price", 100, 100, True),
        ([EN], "utc_open", 5, 100, True),
        ([EN], "utc_open", 3, 3, True),
        ([EN], "utc_open", 3, 100, False),
        ([EN.replace("$100", "$3")], "utc_open", 3, 3, False),
        (["When ETH hits 100, buy $100"], "price", 100, 100, False),
        (["If ETH drops to 1,940, buy $100"], "price", 1940.0, 100, False),
        (["If ETH drops, buy $100"], "price", 100, 100, True),
        ([ZH], "utc_open", 3, 100, False),
        ([ZH], "utc_open", 5, 100, True),
        ([ZH.replace("百分之三", "三个点")], "utc_open", 3, 100, False),
        ([ZH.replace("三", "三点五")], "utc_open", 3.5, 100, False),
        ([EN], "price", None, None, False),
    ],
)
def test_each_figure_keeps_its_role(texts, basis, threshold, usd, expected):
    assert tracking.misread(texts, basis, threshold=threshold, usd=usd) is expected


@pytest.mark.parametrize(
    "again",
    [dict(threshold=3), dict(threshold=1940), dict(usd=3), dict(threshold=None)],
)
def test_asking_wrong_twice_ends_with_the_servers_note(monkeypatch, again):
    created = written(monkeypatch)
    first = call("ask_details", intent="conditional_order", symbol="ETH", threshold=3)
    terms = dict(symbol="ETH", side="buy", usd=100, threshold=1900) | again
    second = call("ask_details", intent="conditional_order", **terms)
    use(monkeypatch, first, second)
    deps = ask(PERCENT)
    # No error reaches the user: the server's note, no form, nothing written.
    assert deps.answer == agent.NOTHING[1] and deps.form is None
    assert not created and not deps.actions and deps.approval is None
