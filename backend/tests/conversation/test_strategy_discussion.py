"""A strategy or repeated rule ("每跌3%就买一张合约") goes to the model, which only
discusses it first. The fixed conditional-order questions are for one-off orders."""

import asyncio

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from app.conversation import agent, tracking
from app.market import markets
from tests.support.models import call, use

STRATEGY = "帮我创建一个策略 nvidia每跌3% 就买一张合约"
ONE_OFF = "英伟达到200就买一张合约 五倍杠杆"
WRITES = {"prepare_action", "propose_strategy", "validate_idea", "suggest_memory"}
REPEATED = [
    STRATEGY,
    "nvidia每跌3%就买一张合约",
    "英伟达每下跌百分之三买一张",
    "ETH每次跌3%就做多一张",
    "帮我做一个策略：ETH跌到3000就买一张合约",
    "buy one NVDA contract for every 3% drop",
    "buy 1 contract each time ETH drops 3%",
    "whenever ETH falls below 3000 buy one contract",
    "create a strategy: buy one ETH contract if it falls 3%",
]


@pytest.fixture(autouse=True)
def listed(monkeypatch):
    monkeypatch.setattr(
        markets, "venue", lambda c: {"coin": c} if c in ("xyz:NVDA", "ETH") else None
    )


def asked(question):
    return tracking.clarify(question, tracking.merged([question]))


@pytest.mark.parametrize("question", REPEATED)
def test_strategy_or_repeat_is_discussed_not_asked_as_one_order(question):
    assert tracking.discussing(question, [])
    assert tracking.pending(question, []) is None


@pytest.mark.parametrize(
    "question",
    [
        ONE_OFF,
        "every 5 minutes if ETH drops below 3000 buy 1 contract",
    ],
)
def test_one_off_orders_keep_the_fixed_questions(question):
    assert not tracking.discussing(question, [])
    assert tracking.pending(question, []) == (question,)


@pytest.mark.parametrize(
    "question",
    [
        "如果ETH今天跌3%就买100美元",
        "回测 nvidia每跌3%就买一张合约，回看一年",
        "backtest buying one ETH contract for every 3% drop over 365 days",
        "每跌3%提醒我，不要买",
        "帮我跟踪英伟达价格，跌了5%告诉我",
    ],
)
def test_backtests_signals_and_single_orders_are_not_held(question):
    assert not tracking.discussing(question, [])


def test_reply_to_old_fixed_questions_about_a_strategy_goes_to_the_model():
    history = [(STRATEGY, asked(STRATEGY))]
    assert history[0][1].startswith(tracking.ZH)
    assert tracking.discussing("xyz:NVDA，一张", history)
    assert tracking.pending("xyz:NVDA，一张", history) is None


def test_correcting_an_old_order_into_a_repeated_rule_ends_its_questions():
    history = [(ONE_OFF, asked(ONE_OFF))]
    assert tracking.pending("xyz:NVDA 一张", history)
    assert tracking.discussing("改成每跌3%就买一张", history)
    assert tracking.pending("改成每跌3%就买一张", history) is None


def test_second_strategy_or_same_words_again_stay_held():
    history = [(STRATEGY, "先确认几个条件：哪个市场？回看多久？")]
    assert tracking.discussing("xyz:NVDA 每跌3%买一张，回看一年", history)
    assert tracking.discussing("再帮我建一个策略：ETH每涨5%就卖一张", history)
    assert tracking.discussing(STRATEGY, history + [(STRATEGY, "好的。")])


def test_details_confirmation_or_explicit_backtest_go_ahead():
    history = [(STRATEGY, "先确认几个条件：哪个市场？回看多久？")]
    for reply in ("xyz:NVDA，回看一年", "好", "回测 xyz:NVDA 每跌3%买一张，回看一年"):
        assert not tracking.discussing(reply, history)
        assert tracking.repeating(reply, history)


def test_a_new_one_off_order_after_a_strategy_chat_is_its_own():
    history = [(STRATEGY, "先确认几个条件：哪个市场？回看多久？")]
    assert tracking.pending(ONE_OFF, history) == (ONE_OFF,)
    later = history + [(ONE_OFF, asked(ONE_OFF))]
    assert tracking.pending("xyz:NVDA", later) == (ONE_OFF, "xyz:NVDA")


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


def test_first_strategy_turn_reaches_the_model_without_write_tools(monkeypatch):
    created = written(monkeypatch)
    seen = use(monkeypatch, "每跌3%买一张：先确认市场和回看区间？")
    deps = asyncio.run(agent.ask(STRATEGY, [], owner="u", session="s"))
    assert deps.answer == "每跌3%买一张：先确认市场和回看区间？"
    assert not deps.answer.startswith(tracking.ZH) and deps.form is None
    assert deps.discuss and deps.tracking is None
    assert seen.offered == [set()]
    assert not created and not deps.actions and deps.approval is None


def test_a_write_attempt_in_the_first_strategy_turn_creates_nothing(monkeypatch):
    created = written(monkeypatch)
    action = dict(
        kind="alert", symbol="xyz:NVDA", side="buy", quantity="1", threshold=180
    )
    use(monkeypatch, call("prepare_action", action=action), "先确认条件。")
    deps = asyncio.run(agent.ask(STRATEGY, [], owner="u", session="s"))
    assert not created and not deps.actions and deps.approval is None


DISCUSSED = [(STRATEGY, "先确认几个条件：哪个市场？回看多久？")]
ORDER_ALERT = dict(
    kind="alert",
    symbol="xyz:NVDA",
    side="buy",
    usd=100,
    threshold=180,
    direction="below",
    lasts="7d",
)


def tool_return(seen, name):
    return next(
        p.content
        for m in seen[-1]
        for p in getattr(m, "parts", [])
        if getattr(p, "tool_name", None) == name and p.part_kind == "tool-return"
    )


@pytest.mark.parametrize(
    "question",
    ["xyz:NVDA，回看一年", "回测 xyz:NVDA 每跌3%买一张，回看一年"],
)
def test_later_turn_can_backtest_but_never_turns_the_rule_into_one_order(
    monkeypatch, question
):
    created = written(monkeypatch)
    seen = use(monkeypatch, call("prepare_action", action=ORDER_ALERT), "好的。")
    deps = asyncio.run(agent.ask(question, DISCUSSED, owner="u", session="s"))
    assert not deps.discuss and deps.repeat
    assert WRITES <= seen.offered[0]
    refused = tool_return(seen, "prepare_action")
    assert refused["error"] == "policy_blocked" and "Strategy" in refused["detail"]
    assert not created and not deps.actions and deps.approval is None


def test_order_terms_after_a_strategy_chat_follow_their_own_questions(monkeypatch):
    later = DISCUSSED + [(ONE_OFF, asked(ONE_OFF))]
    use(monkeypatch, "OK.")
    deps = asyncio.run(agent.ask("xyz:NVDA", later, owner="u", session="s"))
    assert deps.tracking == (ONE_OFF, "xyz:NVDA") and not deps.repeat


def test_one_off_order_still_gets_the_fixed_questions_before_the_model(monkeypatch):
    seen = use(monkeypatch, "should not run")
    deps = asyncio.run(agent.ask(ONE_OFF, [], owner="u", session="s"))
    assert deps.answer.startswith(tracking.ZH) and not seen


def test_prompt_keeps_repetition_and_size():
    assert "never a\none-off Tracking order" in agent.PROMPT
    assert "never swap in a fixed trigger price or a dollar amount" in agent.PROMPT


FOLLOW_UP = "按上一次买入价算，最多加三次，先帮我看看还缺哪些条件。"


def test_asking_what_is_missing_for_a_recent_rule_is_a_short_discussion():
    assert tracking.discussing(FOLLOW_UP, DISCUSSED)
    assert tracking.discussing("What else is missing?", DISCUSSED)
    assert not tracking.discussing(FOLLOW_UP, [])
    assert not tracking.discussing("回测一年，还缺哪些条件？", DISCUSSED)


def writer(monkeypatch):
    got = []

    def respond(messages, info):
        got.append(
            (
                {t.name for t in info.function_tools},
                info.model_settings["extra_body"]["thinking"]["type"],
                messages[-1].instructions,
            )
        )
        return ModelResponse(parts=[TextPart("缺两项：基准价和最多加几次？")])

    on = {"extra_body": {"thinking": {"type": "enabled"}}}
    model = agent.Writer(FunctionModel(respond))
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model, on))
    return got


@pytest.mark.parametrize("question, history", [(STRATEGY, []), (FOLLOW_UP, DISCUSSED)])
def test_discussion_offers_no_tools_skips_thinking_and_asks_briefly(
    monkeypatch, question, history
):
    got = writer(monkeypatch)
    deps = asyncio.run(agent.ask(question, history, owner="u", session="s"))
    assert deps.discuss and deps.reads == [] and deps.research is None
    ((offered, thinking, instructions),) = got
    assert offered == set() and thinking == "disabled"
    assert agent.DISCUSS.strip() in instructions


def test_other_turns_keep_tools_thinking_and_no_discussion_note(monkeypatch):
    got = writer(monkeypatch)
    asyncio.run(agent.ask("xyz:NVDA，回看一年", DISCUSSED, owner="u", session="s"))
    offered, thinking, instructions = got[0]
    assert WRITES <= offered and "price_history" in offered
    assert thinking == "enabled" and agent.DISCUSS.strip() not in instructions


def test_discussion_note_keeps_the_rule_and_assumes_nothing():
    note = " ".join(agent.DISCUSS.split())
    for phrase in (
        "about 120 Chinese characters",
        "one contract stays one contract",
        "Do not choose or assume leverage",
        "the market or instrument",
        "how many shares one contract is",
        "Do not promise the backtest can add on every step",
        "only the one or two missing details",
        "reference price",
        "most adds",
        "name only the details still missing",
    ):
        assert phrase in note


NO_BACKTEST = "帮我创建一个策略 每当nvidia价格跌3%买1张，先不回测"


@pytest.mark.parametrize(
    "question",
    [
        "每隔3%下跌就买1张NVDA合约",
        NO_BACKTEST,
        "不要回测，每跌3%买一张",
        "每跌3%买一张，暂不模拟",
        "buy one ETH contract every 3% drop, no backtest yet",
        "buy one ETH contract each time it falls 3%, don't backtest it",
    ],
)
def test_spaced_rules_and_declined_backtests_are_still_held(question):
    assert tracking.discussing(question, [])
    assert tracking.pending(question, []) is None


def test_declined_backtest_releases_no_tools(monkeypatch):
    seen = use(monkeypatch, "先确认基准价？")
    deps = asyncio.run(agent.ask(NO_BACKTEST, [], owner="u", session="s"))
    assert deps.discuss and seen.offered == [set()]


def test_declining_a_backtest_keeps_a_one_off_order_on_its_questions():
    question = "ETH跌到3000买一张合约，先不回测"
    assert tracking.research(question) is False
    assert tracking.pending(question, []) == (question,)


def test_a_check_cadence_is_not_a_repeated_rule():
    assert not tracking.strategy("每隔60秒检查一次，英伟达到200就买一张合约")
    assert tracking.research("回测：每跌3%买一张，不要模拟")
