"""Multi-turn idea checks and backtests through the agent. Drafts in memory, a
scripted model and scripted readings: no provider, exchange or database."""

import asyncio

import pytest

from app.conversation import agent, interpreter
from tests.support.models import bars, call, feed, plan, returns, use
from tests.support.readings import from_news, read, valid

FIRST = "测试下这个策略，过去90天，GOOGL 跌3% 买入100美元"
STATED = dict(
    symbols=[dict(ticker="GOOGL", quote="GOOGL")],
    window=dict(days=90, quote="过去90天"),
    side=dict(side="long", quote="买入"),
    entry=dict(rule="跌3% 买入", direction="drops", pct=3, quote="跌3% 买入"),
    amount=dict(value=100, unit="usd", quote="100美元"),
)
BASIS = dict(kind="previous_close", quote="按前收算")
CAPITAL = dict(usd=10000, quote="本金10000美元")


def strategy(act="new", **terms):
    return dict(act=act, task="strategy", terms=terms)


def spec(**kw):
    fields = dict(days=90, hold=90, capital=10000, amount=100)
    return plan(**fields | kw).model_dump()


@pytest.fixture
def lab(monkeypatch):
    """Backtests and ideas that would start, recorded instead."""
    started = []
    monkeypatch.setattr(agent.market_data, "series", feed(bars))
    monkeypatch.setattr(
        agent.work,
        "add",
        lambda owner, kind, spec, session: (
            started.append(spec) or {"id": f"exp-{len(started)}"}
        ),
    )
    monkeypatch.setattr(agent.work, "change", lambda *a: None)

    def idea(owner, spec, session, question):
        started.append(spec | {"question": question})
        return {"id": f"idea-{len(started)}", "kind": "idea"}, True

    monkeypatch.setattr(agent.work, "start_idea", idea)
    monkeypatch.setattr(agent.work, "public", lambda row: row)
    return started


class Chat:
    """One conversation: each turn passes the previous turns as history."""

    def __init__(self, owner="u", session="s"):
        self.owner, self.session, self.turns = owner, session, []

    def say(self, question):
        done = asyncio.run(
            agent.ask(question, self.turns, owner=self.owner, session=self.session)
        )
        self.turns.append((question, done.answer))
        return done


@pytest.mark.parametrize(
    "words,hold,terms",
    [
        ("持有到期末", 4, dict(hold=dict(to_end=True, quote="持有到期末"))),
        (
            "全程锁仓，期间一股都别抛",
            4,
            dict(hold=dict(to_end=True, quote="全程锁仓，期间一股都别抛")),
        ),
        (
            "keep every lot unsold throughout the study",
            4,
            dict(
                hold=dict(
                    to_end=True, quote="keep every lot unsold throughout the study"
                )
            ),
        ),
    ],
)
def test_holding_to_the_end_never_starts_an_early_sale(
    monkeypatch, lab, words, hold, terms
):
    question = f"{FIRST}，按前收算，本金10000美元，{words}"
    read(monkeypatch, strategy(**STATED, basis=BASIS, capital=CAPITAL, **terms))
    seen = use(monkeypatch, call("propose_strategy", plan=spec(hold=hold)), "收到")
    done = Chat().say(question)
    assert not lab and not done.plan_id
    assert returns(seen)[0]["error"] == "clarification_required"
    # The server asks once, with the real hold, and records that offer.
    assert (
        done.answer.startswith("请确认回测条款：GOOGL") and "90 个交易日" in done.answer
    )


def test_misread_amount_or_postponement_starts_nothing(monkeypatch, lab):
    hold = dict(hold=dict(sessions=4, quote="持有4天"))
    stated = STATED | dict(amount=dict(value=100, unit="usd", quote="每笔100美元"))
    read(monkeypatch, strategy(**stated, basis=BASIS, capital=CAPITAL, **hold))
    seen = use(
        monkeypatch, call("propose_strategy", plan=spec(hold=4, amount=10)), "收到"
    )
    done = Chat().say(f"{FIRST}，按前收算，本金10000美元，持有4天，每笔100美元")
    assert not lab and returns(seen)[0]["detail"].endswith(
        "Different: amount. Nothing started."
    )
    read(monkeypatch, strategy("defer", **STATED, basis=BASIS, capital=CAPITAL, **hold))
    use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "收到")
    done = Chat(session="other").say(
        f"{FIRST}，按前收算，本金10000美元，持有4天，先放一边，这回免了"
    )
    assert not lab and not done.plan_id


def test_recap_then_any_confirmation_starts_exactly_once(monkeypatch, lab):
    chat = Chat()
    read(
        monkeypatch,
        strategy(**STATED),
        strategy(
            "update",
            hold=dict(to_end=True, quote="买入后一直持有"),
            capital=dict(usd=10000, quote="初始资金10000美元"),
        ),
        strategy(
            "update",
            basis=dict(kind="previous_close", quote="用昨儿收市时那个数字当参照"),
        ),
        dict(act="confirm", task="strategy"),
        dict(act="confirm", task="strategy"),
    )
    # The server, not the model's own question, says what it holds and needs.
    use(monkeypatch, "每笔拿多长？本金多少？")
    asked = chat.say(FIRST)
    assert asked.answer.startswith("尚未开始。已记录：标的 GOOGL；回测过去 90 天；做多")
    assert asked.answer.endswith("还缺：持有方式、本金、基准价。")
    use(monkeypatch, "从哪个价格算起？")
    second = chat.say("买入后一直持有，初始资金10000美元").answer
    assert "本金 10,000 美元" in second and second.endswith("还缺：基准价。")
    use(monkeypatch, "确认这样回测吗？")
    recap = chat.say("用昨儿收市时那个数字当参照")
    assert recap.answer.startswith("请确认回测条款") and "较前收跌 3%" in recap.answer
    seen = use(monkeypatch, call("propose_strategy", plan=spec()), "已开始回测。")
    done = chat.say("就照你写的执行这次回测吧")
    assert done.plan_id == "exp-1" and len(lab) == 1 and lab[0]["hold"] == 90
    assert returns(seen)[0]["status"] == "backtest_running_in_experiments"
    # A repeated confirmation finds the draft started: nothing new.
    seen = use(monkeypatch, call("propose_strategy", plan=spec()), "已开始。")
    again = chat.say("确认")
    assert len(lab) == 1 and not again.plan_id
    assert returns(seen)[0]["error"] == "clarification_required"


def test_a_change_after_the_recap_needs_a_new_confirmation(monkeypatch, lab):
    chat = Chat()
    read(
        monkeypatch,
        strategy(
            **STATED,
            basis=BASIS,
            capital=CAPITAL,
            hold=dict(to_end=True, quote="一直持有"),
        ),
        strategy("update", window=dict(days=180, quote="改成180天")),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "好的")
    chat.say(f"{FIRST}，按前收算，本金10000美元，一直持有")
    use(monkeypatch, "好的")
    recap = chat.say("改成180天")
    assert "过去 180 天" in recap.answer and "180 个交易日" in recap.answer
    use(monkeypatch, call("propose_strategy", plan=spec(days=180, hold=180)), "开始")
    assert chat.say("确认").plan_id and lab[0]["days"] == 180


def test_without_a_reading_nothing_starts(monkeypatch, lab):
    read(monkeypatch, None)
    seen = use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "已开始回测。")
    done = Chat().say(f"{FIRST}，按前收算，本金10000美元，持有4天")
    assert not lab and returns(seen)[0]["error"] == "clarification_required"
    assert done.answer.startswith("未能确认这条消息的意图")


def test_ordinary_answers_do_not_wait_for_the_reading(monkeypatch, lab):
    answered = asyncio.Event()

    async def late(latest, earlier, before, draft):
        await asyncio.wait_for(answered.wait(), 5)  # Deadlocks if the model waits.
        return valid(dict(act="other"))

    monkeypatch.setattr(interpreter, "read", late)

    def respond(messages, info):
        answered.set()
        from pydantic_ai.messages import ModelResponse, TextPart

        return ModelResponse(parts=[TextPart("GOOGL 是谷歌的股票代码。")])

    from pydantic_ai.models.function import FunctionModel

    monkeypatch.setattr(agent, "assistant", lambda: agent.build(FunctionModel(respond)))
    done = Chat().say("GOOGL 是什么？")
    assert done.answer == "GOOGL 是谷歌的股票代码。" and not lab


def test_holding_past_365_days_is_refused_not_shortened(monkeypatch, lab):
    terms = STATED | dict(window=dict(days=400, quote="过去400天"))
    read(
        monkeypatch,
        strategy(
            **terms,
            basis=BASIS,
            capital=CAPITAL,
            hold=dict(to_end=True, quote="一直持有"),
        ),
    )
    seen = use(
        monkeypatch, call("propose_strategy", plan=spec(days=400, hold=365)), "开始"
    )
    done = Chat().say(
        "测试下这个策略，过去400天，GOOGL 跌3% 买入100美元，按前收算，"
        "本金10000美元，一直持有"
    )
    assert not lab and returns(seen)[0]["error"] == "policy_blocked"
    assert done.answer.startswith("尚未开始。持有到期末需要每笔持有 400 个交易日")


def test_offered_window_starts_an_idea_only_after_confirmation(monkeypatch, lab):
    chat = Chat()
    question = "帮我验证生物科技板块有没有上涨"
    read(
        monkeypatch,
        dict(
            act="new",
            task="idea",
            terms=dict(
                symbols=[dict(ticker="XBI", quote="生物科技板块")],
                hypothesis=dict(
                    text="生物科技板块上涨", quote="生物科技板块有没有上涨"
                ),
            ),
        ),
        dict(act="confirm", task="idea"),
    )
    idea = dict(
        title="Biotech",
        hypothesis="XBI rose",
        symbols=["XBI"],
        days=60,
        method="Total return",
    )
    seen = use(
        monkeypatch,
        call("validate_idea", idea=idea),
        call("offer_terms", terms=dict(window=dict(days=60))),
    )
    offered = chat.say(question)
    assert not lab and returns(seen)[0]["error"] == "clarification_required"
    assert (
        offered.answer.startswith("请确认验证条款")
        and "过去 60 天（建议）" in offered.answer
    )
    use(monkeypatch, call("validate_idea", idea=idea), "已开始。")
    done = chat.say("按建议")
    assert lab == [idea | {"question": question}] and done.actions[0]["kind"] == "idea"


def test_offers_cannot_replace_the_users_terms(monkeypatch, lab):
    read(monkeypatch, strategy(**STATED))
    seen = use(
        monkeypatch,
        call("offer_terms", terms=dict(amount=dict(value=50, unit="usd"))),
        "每笔拿多长？",
    )
    done = Chat().say(FIRST)
    assert done.answer == "每笔拿多长？" and not lab
    assert "Keep the user's own amount" in str(seen[1][-1].parts)


def test_a_finished_check_runs_again_for_another_symbol(monkeypatch, lab):
    chat = Chat()
    read(
        monkeypatch,
        dict(
            act="new",
            task="idea",
            terms=dict(
                symbols=[dict(ticker="NVDA", quote="nvidia")],
                window=dict(days=45, quote="45天"),
                hypothesis=dict(text="NVDA 上涨", quote="涨了多少"),
            ),
        ),
        dict(
            act="update",
            task="idea",
            terms=dict(symbols=[dict(ticker="MSFT", quote="MSFT")]),
        ),
    )
    idea = dict(
        title="NVDA", hypothesis="NVDA rose", symbols=["NVDA"], days=45, method="Return"
    )
    use(monkeypatch, call("validate_idea", idea=idea), "已开始。")
    chat.say("nvidia 45天涨了多少")
    use(
        monkeypatch,
        call("validate_idea", idea=idea | {"symbols": ["MSFT"]}),
        "已开始。",
    )
    chat.say("一样的算法挪到微软 MSFT 身上")
    assert [s["symbols"] for s in lab] == [["NVDA"], ["MSFT"]]
    assert lab[1]["days"] == 45


def test_cancel_drops_the_draft(monkeypatch, lab):
    chat = Chat()
    read(
        monkeypatch,
        strategy(**STATED),
        dict(act="cancel", task="strategy"),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "每笔拿多长？")
    chat.say(FIRST)
    use(monkeypatch, "好的")
    assert chat.say("算了，不测了").answer == "已取消待定的回测，未启动任何任务。"
    seen = use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "开始")
    done = chat.say("确认")
    assert not lab and returns(seen)[0]["error"] == "clarification_required"
    assert done.answer == "没有待确认的条款，未启动任何任务。"


def test_drafts_belong_to_one_owner_and_conversation(monkeypatch, lab):
    read(
        monkeypatch,
        strategy(
            **STATED,
            basis=BASIS,
            capital=CAPITAL,
            hold=dict(to_end=True, quote="一直持有"),
        ),
        dict(act="confirm", task="strategy"),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "好的")
    Chat().say(f"{FIRST}，按前收算，本金10000美元，一直持有")
    for other in (Chat(owner="v"), Chat(session="t")):
        seen = use(monkeypatch, call("propose_strategy", plan=spec()), "开始")
        assert not other.say("确认").plan_id
        assert returns(seen)[0]["error"] == "clarification_required"
    assert not lab


def test_a_change_that_does_not_match_keeps_nothing_running(monkeypatch, lab):
    """The user asks for 50; the reading pairs the words with 10. The old 100 is not
    trusted either: nothing runs until the user confirms the recap."""
    hold = dict(hold=dict(sessions=4, quote="持有4天"))
    wrong = dict(amount=dict(value=10, unit="usd", quote="每笔改成50美元"))
    for setup in ("defer", "started", "same_turn"):
        chat = Chat(session=setup)
        first = strategy(
            "defer" if setup == "defer" else "new",
            **STATED,
            basis=BASIS,
            capital=CAPITAL,
            **hold,
        )
        change = strategy("update", **wrong)
        if setup == "same_turn":
            change["terms"]["capital"] = dict(usd=800, quote="本金800美元")
        read(monkeypatch, first, change, dict(act="confirm", task="strategy"))
        use(
            monkeypatch,
            *(
                [call("propose_strategy", plan=spec(hold=4))]
                if setup == "started"
                else []
            ),
            "好",
        )
        chat.say(f"{FIRST}，按前收算，本金10000美元，持有4天")
        before = len(lab)
        capital = 800 if setup == "same_turn" else 10000
        seen = use(
            monkeypatch,
            call("propose_strategy", plan=spec(hold=4, capital=capital)),
            "好",
        )
        done = chat.say(
            "每笔改成50美元" + ("，本金800美元" if setup == "same_turn" else "")
        )
        assert len(lab) == before and returns(seen)[0]["held"]
        assert "未核对到你的修改，仍为原值" in done.answer
        # Confirming that recap is explicit consent to the value it shows.
        use(
            monkeypatch,
            call("propose_strategy", plan=spec(hold=4, capital=capital)),
            "好",
        )
        assert chat.say("确认").plan_id and len(lab) == before + 1


def test_confirming_terms_never_recapped_asks_first(monkeypatch, lab):
    chat = Chat()
    hold = dict(hold=dict(sessions=4, quote="持有4天"))
    read(
        monkeypatch,
        strategy(**STATED, basis=BASIS, capital=CAPITAL, **hold),
        dict(act="confirm", task="strategy"),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "这些条款都清楚了。")
    chat.say(f"{FIRST}，按前收算，本金10000美元，持有4天")
    seen = use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "开始")
    recap = chat.say("确认")
    assert not lab and returns(seen)[0]["held"]
    assert recap.answer.startswith("请确认回测条款")
    use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "开始")
    assert chat.say("确认").plan_id and len(lab) == 1


@pytest.mark.parametrize(
    "quote", ["每笔100股", "每笔100张", "100 shares each", "每笔100欧元", "每笔100%"]
)
def test_another_unit_is_never_read_as_dollars(monkeypatch, lab, quote):
    hold = dict(hold=dict(sessions=4, quote="持有4天"))
    amount = dict(amount=dict(value=100, unit="usd", quote=quote))
    read(monkeypatch, strategy(**STATED | amount, basis=BASIS, capital=CAPITAL, **hold))
    seen = use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "开始")
    done = Chat().say(
        f"测试下这个策略，过去90天，GOOGL 跌3% 买入，{quote}，"
        "按前收算，本金10000美元，持有4天"
    )
    assert not lab and returns(seen)[0]["held"]
    assert "每笔金额" in done.answer


def test_postponing_states_what_the_server_kept(monkeypatch, lab):
    chat = Chat()
    hold = dict(hold=dict(sessions=5, quote="拿五个交易日"))
    capital = dict(usd=2000, quote="本金2千美元")
    read(
        monkeypatch,
        strategy(**STATED, basis=BASIS, **hold),
        strategy("defer", capital=capital),
        dict(act="confirm", task="strategy"),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "本金多少？")
    chat.say(f"{FIRST}，按前收算，拿五个交易日")
    # The model claims a recorded value and asks to confirm; the server's draft
    # decides what the reply says, and nothing is offered while postponed.
    use(monkeypatch, "本金设为2000，确认吗？")
    later = chat.say("本金2千美元，但先别算。").answer
    assert later.startswith("好的，先不开始。已记录：标的 GOOGL")
    assert "本金 2,000 美元" in later and later.endswith("我会先列出条款请你确认。")
    terms = spec(hold=5, capital=2000)
    use(monkeypatch, call("propose_strategy", plan=terms), "开始")
    assert chat.say("确认").answer.startswith("请确认回测条款") and not lab
    seen = use(monkeypatch, call("propose_strategy", plan=terms))
    done = chat.say("确认")
    assert done.plan_id and len(lab) == 1 and not returns(seen)[0].get("held")


def test_postponing_a_change_that_did_not_match_keeps_nothing(monkeypatch, lab):
    chat = Chat()
    read(
        monkeypatch,
        strategy(**STATED),
        strategy("defer", capital=dict(usd=2000, quote="本金3千美元")),
        None,
    )
    use(monkeypatch, "本金多少？")
    chat.say(FIRST)
    use(monkeypatch, "本金设为2000，确认吗？")
    later = chat.say("本金3千美元，但先别算。").answer
    assert later.startswith("好的，先不开始。") and "本金 2,000" not in later
    assert (
        "还缺：持有方式、本金、基准价。" in later
        and "未能在原话中核对到：本金" in later
    )
    # Without a reading the model cannot know what was kept: the server says.
    use(monkeypatch, "已把本金改为3000。")
    unread = chat.say("本金3千美元").answer
    assert (
        unread == "未能确认这条消息是否改动了待定条款，条款保持不变，未启动任何任务。"
    )
    assert not lab


def test_postponing_a_recap_needs_a_new_recap(monkeypatch, lab):
    chat = Chat()
    hold = dict(hold=dict(to_end=True, quote="持有到期末"))
    read(
        monkeypatch,
        strategy(**STATED, basis=BASIS, capital=CAPITAL, **hold),
        dict(act="defer", task="strategy"),
        dict(act="confirm", task="strategy"),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "收到")
    first = chat.say(f"{FIRST}，按前收算，本金10000美元，持有到期末")
    assert first.answer.startswith("请确认回测条款")
    use(monkeypatch, "好的")
    assert chat.say("先搁置，我还没决定").answer.startswith("好的，先不开始。")
    use(monkeypatch, call("propose_strategy", plan=spec()), "开始")
    assert chat.say("确认").answer.startswith("请确认回测条款") and not lab
    use(monkeypatch, call("propose_strategy", plan=spec()))
    assert chat.say("确认").plan_id and len(lab) == 1


def test_no_offer_while_the_user_postpones(monkeypatch, lab):
    chat = Chat()
    hold = dict(hold=dict(sessions=4, quote="持有4天"))
    stated = {k: v for k, v in STATED.items() if k != "window"}
    read(
        monkeypatch,
        strategy("defer", **stated, basis=BASIS, capital=CAPITAL, **hold),
        dict(act="confirm", task="strategy"),
    )
    offer = call("offer_terms", terms=dict(window=dict(days=90)))
    use(monkeypatch, offer)
    later = chat.say("GOOGL 跌3% 买入100美元，按前收算，本金10000美元，持有4天，先别跑")
    assert (
        later.answer.startswith("好的，先不开始。") and "还缺：回测区间" in later.answer
    )
    use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "开始")
    assert not chat.say("确认").plan_id and not lab


def test_hold_to_the_end_without_a_period_is_stated_not_a_crash(monkeypatch, lab):
    stated = {k: v for k, v in STATED.items() if k != "window"}
    hold = dict(hold=dict(to_end=True, quote="一直持有"))
    read(monkeypatch, strategy(**stated, **hold))
    use(monkeypatch, "回测多长时间？")
    answer = Chat().say("GOOGL 跌3% 买入100美元，一直持有").answer
    assert "每笔一直持有到回测结束" in answer and "还缺：回测区间" in answer
    assert not lab


@pytest.mark.parametrize("act", ["other", "discuss", "defer"])
def test_an_offer_needs_a_request_to_go_ahead(monkeypatch, lab, act):
    chat = Chat()
    stated = {k: v for k, v in STATED.items() if k != "window"}
    rest = dict(basis=BASIS, capital=CAPITAL, hold=dict(sessions=4, quote="持有4天"))
    read(
        monkeypatch,
        strategy(**stated, **rest),
        dict(act=act, task="strategy" if act != "other" else "none"),
        dict(act="confirm", task="strategy"),
    )
    use(monkeypatch, "回测多长时间？")
    chat.say("GOOGL 跌3% 买入100美元，按前收算，本金10000美元，持有4天")
    use(monkeypatch, call("offer_terms", terms=dict(window=dict(days=90))))
    reply = chat.say("这个策略一般怎么评估？").answer
    assert "（建议）" not in reply and "还缺：回测区间" in reply
    use(monkeypatch, call("propose_strategy", plan=spec(hold=4)), "开始")
    assert not chat.say("确认").plan_id and not lab


@pytest.mark.parametrize(
    "reading_",
    [
        dict(act="cancel", task="strategy"),
        dict(act="defer", task="strategy"),
        None,
        dict(act="discuss", task="strategy"),
        dict(act="other"),
        strategy("update", window=dict(days=90, quote="还是过去90天")),
    ],
    ids=["cancel", "defer", "unread", "discuss", "other", "same-update"],
)
def test_a_model_question_never_claims_a_start(monkeypatch, lab, reading_):
    chat = Chat()
    hold = dict(hold=dict(sessions=4, quote="持有4天"))
    read(
        monkeypatch,
        strategy(**STATED, basis=BASIS, capital=CAPITAL, **hold),
        reading_,
    )
    use(monkeypatch, "收到")
    chat.say(f"{FIRST}，按前收算，本金10000美元，持有4天，先列条款")
    false = "已启动回测，是否还想调整窗口？"
    use(monkeypatch, call("ask_details", intent="strategy", question=false))
    answer = chat.say("还是过去90天，算了").answer
    assert "已启动" not in answer and not lab


# Price alerts and conditional orders (INT-02 S2).
@pytest.fixture
def desk(monkeypatch):
    """Alerts and order reviews that would be created, recorded instead."""
    from decimal import Decimal

    from app.conversation import tracking
    from app.market import markets

    made = []
    monkeypatch.setattr(markets, "venue", lambda c: {"coin": c} if c == "ETH" else None)
    monkeypatch.setattr(tracking, "mid", lambda coin: Decimal("2100"))

    def dispatch(owner, action, session, background=False, **_):
        made.append(action)
        return {"id": f"card-{len(made)}", "kind": action.kind, "state": "active"}

    monkeypatch.setattr(agent.tools, "dispatch", dispatch)
    return made


ETH = [dict(ticker="ETH", quote="ETH")]
ALERT_ASK = "ETH 跌到 2000 美元提醒我"
PLAIN_ALERT = dict(kind="alert", symbol="ETH", threshold=2000, direction="below")


def test_an_alert_starts_once_from_the_users_words(monkeypatch, desk):
    trigger = dict(
        price=2000,
        direction="below",
        direction_quote="跌到 2000 美元",
        quote="跌到 2000 美元",
    )
    reading_ = dict(act="new", task="alert", terms=dict(symbols=ETH, trigger=trigger))
    again = dict(act="confirm", task="alert")
    read(monkeypatch, reading_, again)
    use(monkeypatch, call("prepare_action", action=PLAIN_ALERT), "已创建提醒。")
    chat = Chat()
    done = chat.say(ALERT_ASK)
    assert [a.threshold for a in desk] == [2000] and done.actions
    # The same draft cannot start a second alert.
    seen = use(monkeypatch, call("prepare_action", action=PLAIN_ALERT), "好的。")
    chat.say("确认")
    assert len(desk) == 1 and returns(seen)[0]["error"] == "clarification_required"


def test_an_alert_without_its_price_says_what_is_missing(monkeypatch, desk):
    read(monkeypatch, dict(act="new", task="alert", terms=dict(symbols=ETH)))
    use(monkeypatch, "好的，我会在 ETH 到价时提醒你。")
    done = Chat().say("ETH 到价提醒我")
    assert (
        done.answer == "尚未创建。已记录：标的 ETH；市场：Hyperliquid Testnet 永续。"
        "还缺：触发价格。"
    )
    assert not desk


def test_a_conditional_order_missing_its_size_gets_the_servers_question(
    monkeypatch, desk
):
    terms = dict(
        symbols=ETH,
        trigger=dict(price=2000, quote="到 2000"),
        trade=dict(side="buy", quote="买"),
    )
    read(monkeypatch, dict(act="new", task="tracking", terms=terms))
    # The model claims it is done; the server's question replaces that.
    use(monkeypatch, "已为你设置条件单。")
    done = Chat().say("ETH 到 2000 就买")
    assert done.answer.startswith("请确认这笔条件单。") and "已设置" not in done.answer
    assert "现为 2100，按跌到或低于 2000 美元时触发" in done.answer
    assert done.form["symbol"] == "ETH" and done.form["missing"] == ["size"]
    assert not desk


def test_postponing_an_order_creates_nothing_and_says_what_is_kept(monkeypatch, desk):
    order = dict(PLAIN_ALERT, side="buy", usd=100)
    ask = "ETH 跌到 2000 美元就买 100 美元，先别建"
    terms = dict(
        symbols=ETH,
        trigger=dict(
            price=2000,
            direction="below",
            direction_quote="跌到 2000 美元",
            quote="跌到 2000 美元",
        ),
        trade=dict(side="buy", quote="买"),
        amount=dict(value=100, unit="usd", quote="100 美元"),
    )
    read(monkeypatch, dict(act="defer", task="tracking", terms=terms))
    seen = use(monkeypatch, call("prepare_action", action=order), "好的。")
    done = Chat().say(ask)
    assert not desk and returns(seen)[0]["held"]
    assert done.answer.startswith(
        "好的，先不开始。已记录：标的 ETH；市场：Hyperliquid Testnet 永续；"
        "跌到或低于 2,000"
    )


ORDER_ASK = "ETH 跌到 2000 美元就买 100 美元"
ORDER = dict(PLAIN_ALERT, side="buy", usd=100)
ORDER_TERMS = dict(
    symbols=ETH,
    trigger=dict(
        price=2000,
        direction="below",
        direction_quote="跌到 2000 美元",
        quote="跌到 2000 美元",
    ),
    trade=dict(side="buy", quote="买"),
    amount=dict(value=100, unit="usd", quote="100 美元"),
)


@pytest.mark.parametrize(
    "replies,made,server",
    [
        # An alert card was made: it is never a fill.
        ([call("prepare_action", action=PLAIN_ALERT), "已成交。"], 1, "卡片"),
        # Nothing was made: nothing was executed or started either.
        (["已启动监控并成交。"], 0, "本轮未创建或执行任何操作"),
    ],
)
def test_an_unprefixed_answer_cannot_claim_a_fill(
    monkeypatch, desk, replies, made, server
):
    trigger = dict(
        price=2000,
        direction="below",
        direction_quote="跌到 2000 美元",
        quote="跌到 2000 美元",
    )
    reading_ = dict(act="new", task="alert", terms=dict(symbols=ETH, trigger=trigger))
    read(monkeypatch, reading_ if made else dict(act="other", task="none"))
    seen = use(monkeypatch, *replies)
    done = Chat().say(ALERT_ASK if made else "ETH 现在怎么样")
    assert len(desk) == made and "成交" not in done.answer and server in done.answer
    assert "Say only what the tool results show" in str(seen[-1][-1])


def test_a_fill_read_from_the_account_may_be_reported(monkeypatch):
    monkeypatch.setattr(
        agent.tools, "order_status", lambda owner, oid: {"status": "filled"}
    )
    read(monkeypatch, dict(act="other", task="none"))
    use(monkeypatch, call("order_status", oid="7"), "订单 7 已成交。")
    assert Chat().say("订单 7 成交了吗").answer == "订单 7 已成交。"


@pytest.mark.parametrize(
    "reading_,question",
    [
        (dict(act="new", task="alert", terms=dict(symbols=ETH)), "ETH 到价提醒我"),
        (dict(act="defer", task="none"), "每小时找 ETH 新闻的事先放一边"),
        (dict(act="discuss", task="none"), "每小时找 ETH 新闻值得做吗"),
        (None, "每小时找 ETH 新闻"),
    ],
)
def test_a_news_search_needs_a_reading_that_asks_for_one(
    monkeypatch, desk, reading_, question
):
    news = dict(kind="task", query="ETH", source="Hacker News", interval=3600)
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    read(monkeypatch, reading_)
    seen = use(monkeypatch, call("prepare_action", action=news), "好的。")
    Chat().say(question)
    (refusal,) = returns(seen)
    assert refusal["held"] and "Nothing" in refusal["detail"] and not desk


def test_a_news_search_the_reading_found_asked_is_created(monkeypatch, desk):
    news = dict(kind="task", query="ETH", source="Hacker News", interval=3600)
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    question = "每小时在 Hacker News 上找 ETH 的消息"
    read(monkeypatch, from_news(question, news))
    use(monkeypatch, call("prepare_action", action=news), "已创建。")
    Chat().say(question)
    assert [a.kind for a in desk] == ["task"]


async def _true():
    return True


def test_a_failed_order_start_is_stated_by_the_server(monkeypatch, desk):
    from app.errors import AddressRequired

    def unbound(*a, **k):
        raise AddressRequired()

    monkeypatch.setattr(agent.tools, "dispatch", unbound)
    read(monkeypatch, dict(act="new", task="tracking", terms=ORDER_TERMS))
    # The model invents its own reason; the server's check is what is shown.
    use(
        monkeypatch,
        call("prepare_action", action=ORDER),
        "ETH 未列入 Hyperliquid，建议改为 24 小时。",
    )
    done = Chat().say(ORDER_ASK)
    assert done.answer.startswith("尚未创建。已记录：标的 ETH")
    assert done.answer.endswith("请先在「连接」中绑定 Testnet 公共地址。")
    assert "未列入" not in done.answer and done.access == "address"


def test_a_ready_order_the_model_did_not_create_gets_the_servers_recap(
    monkeypatch, desk
):
    read(monkeypatch, dict(act="new", task="tracking", terms=ORDER_TERMS))
    use(monkeypatch, "ETH 未列入 Hyperliquid，建议改为 24 小时。")
    done = Chat().say(ORDER_ASK)
    assert done.answer.startswith("请确认条件单条款") and "未列入" not in done.answer
    assert not desk


def test_research_only_states_that_orders_are_unavailable(monkeypatch, desk):
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "fixture")
    monkeypatch.setenv("PINGAI_WORKSPACE_MODE", "research")
    read(monkeypatch, dict(act="new", task="tracking", terms=ORDER_TERMS))
    seen = use(monkeypatch, call("prepare_action", action=ORDER), "请核对。")
    done = Chat().say(ORDER_ASK)
    assert returns(seen)[0]["error"] == "policy_blocked" and not desk
    assert done.answer.startswith("本环境仅供研究") and done.form is None


NEWS = dict(kind="task", query="ETH", source="Hacker News", interval=3600)


@pytest.mark.parametrize("second", [dict(query="BTC"), dict(interval=7200), {}])
def test_one_request_writes_at_most_one_scheduled_search(monkeypatch, desk, second):
    # The judge agreeing twice cannot add a second, different task (04).
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    question = "每小时在 Hacker News 上找 ETH 的消息"
    read(monkeypatch, from_news(question, NEWS))
    seen = use(
        monkeypatch,
        call("prepare_action", action=NEWS),
        call("prepare_action", action=NEWS | second),
        "好的。",
    )
    Chat().say(question)
    _, refused = returns(seen)
    assert [a.kind for a in desk] == ["task"] and refused["reason"] == "budget"


def test_replacing_a_pending_buy_with_an_alert_trades_nothing(monkeypatch, desk):
    # "Cancel the pending buy" means the review card, which the server voids; the
    # reading found only the alert, so no exchange order is cancelled (fork, S2).
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    trigger = dict(
        price=1900,
        direction="below",
        direction_quote="低于 1900 美元",
        quote="低于 1900 美元",
    )
    question = "取消刚才那笔待批买单，改为 ETH 低于 1900 美元只提醒，别买"
    terms = dict(symbols=[dict(ticker="ETH", quote="ETH")], trigger=trigger)
    read(monkeypatch, dict(act="new", task="alert", terms=terms))
    seen = use(
        monkeypatch, call("prepare_action", action=dict(kind="cancel_all")), "好"
    )
    done = Chat().say(question)
    (refused,) = returns(seen)
    assert "not a trade" in refused["detail"] and not desk and done.approval is None


def test_a_trade_asked_beside_an_alert_passes_the_reading_gate(monkeypatch, desk):
    # The reading names the trade beside the alert; later checks still apply.
    trigger = dict(
        price=1900,
        direction="below",
        direction_quote="低于 1900 美元",
        quote="低于 1900 美元",
    )
    terms = dict(symbols=[dict(ticker="ETH", quote="ETH")], trigger=trigger)
    asked = dict(act="new", task="alert", terms=terms, also=["trade"])
    alone = dict(act="new", task="alert", terms=terms)
    close = dict(kind="close", symbol="BTC")
    question = "ETH 低于 1900 美元提醒我，另外现在平掉 BTC"
    found = []
    for reading_ in (asked, alone):
        read(monkeypatch, reading_)
        seen = use(monkeypatch, call("prepare_action", action=close), "好")
        Chat(session=str(len(found))).say(question)
        found.append("not a trade" in returns(seen)[0].get("detail", ""))
    assert found == [False, True] and not desk


ETH_NEWS = dict(search=dict(query="ETH", quote="ETH 新闻"))
HOURLY = dict(cadence=dict(seconds=3600, quote="每小时"))
ON_HN = dict(source=dict(name="Hacker News", quote="Hacker News"))


def test_a_scheduled_search_is_built_over_turns_and_created_once(monkeypatch, desk):
    # Missing source first, then given; refreshing keeps the draft (server-side).
    judged = []

    async def judge(*a):
        judged.append(a)
        return True

    monkeypatch.setattr(agent.intent, "judge", judge)
    read(
        monkeypatch,
        dict(act="new", task="news", terms=ETH_NEWS | HOURLY),
        dict(act="update", task="news", terms=ON_HN),
        dict(act="confirm", task="news"),
    )
    chat = Chat()
    seen = use(monkeypatch, call("prepare_action", action=NEWS), "已创建。")
    first = chat.say("每小时找 ETH 新闻")
    assert first.answer.startswith("尚未创建。已记录：检索 ETH；每 1 小时。还缺：来源")
    assert returns(seen)[0]["error"] == "clarification_required" and not desk
    use(monkeypatch, call("prepare_action", action=NEWS), "已创建。")
    chat.say("用 Hacker News")
    assert [a.query for a in desk] == ["ETH"] and len(judged) == 1
    # The same terms cannot create a second search.
    seen = use(monkeypatch, call("prepare_action", action=NEWS), "好的。")
    chat.say("确认")
    assert len(desk) == 1 and returns(seen)[0]["error"] == "clarification_required"


def test_a_withdrawn_search_creates_nothing(monkeypatch, desk):
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    read(
        monkeypatch,
        dict(act="new", task="news", terms=ETH_NEWS | HOURLY),
        dict(act="cancel", task="news"),
    )
    chat = Chat()
    use(monkeypatch, "好的。")
    chat.say("每小时找 ETH 新闻")
    seen = use(monkeypatch, call("prepare_action", action=NEWS), "已创建。")
    done = chat.say("算了，不用找了")
    assert done.answer == "已取消待定的定时检索，未启动任何任务。"
    assert returns(seen)[0]["held"] and not desk


def test_a_search_unlike_the_draft_is_refused(monkeypatch, desk):
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    question = "每小时在 Hacker News 上找 ETH 新闻"
    read(monkeypatch, dict(act="new", task="news", terms=ETH_NEWS | HOURLY | ON_HN))
    seen = use(
        monkeypatch, call("prepare_action", action=NEWS | dict(interval=7200)), "好"
    )
    done = Chat().say(question)
    assert "Different: cadence" in returns(seen)[0]["detail"] and not desk
    # Only the server's words: nothing was created, and what it holds.
    assert done.answer.startswith(agent.NOTHING[0]) and done.answer.endswith(
        "尚未创建。已记录：检索 ETH；来源 Hacker News；每 1 小时。"
    )


SPOT_TERMS = ORDER_TERMS | dict(market=dict(kind="spot", quote="现货"))


def test_a_spot_order_gets_no_perp_form_or_review(monkeypatch, desk):
    read(
        monkeypatch,
        dict(act="new", task="tracking", terms=SPOT_TERMS),
        dict(act="update", task="tracking", terms=dict(amount=ORDER_TERMS["amount"])),
    )
    chat = Chat()
    seen = use(monkeypatch, call("prepare_action", action=ORDER), "请核对。")
    first = chat.say("ETH 现货跌到 2000 美元就买 100 美元")
    assert returns(seen)[0]["error"] == "policy_blocked" and not desk
    assert first.answer.startswith("尚未创建。Hyperliquid Testnet") and not first.form
    # Restating the amount keeps the spot request, and the refusal.
    seen = use(monkeypatch, call("prepare_action", action=ORDER), "请核对。")
    again = chat.say("100 美元")
    assert again.answer.startswith("尚未创建。Hyperliquid Testnet") and not desk


def test_a_spot_alert_on_a_listed_coin_is_refused(monkeypatch, desk):
    terms = dict(
        symbols=ETH,
        market=dict(kind="spot", quote="现货"),
        trigger=dict(price=2000, quote="2000 美元"),
    )
    read(monkeypatch, dict(act="new", task="alert", terms=terms))
    use(monkeypatch, call("prepare_action", action=PLAIN_ALERT), "已创建。")
    done = Chat().say("ETH 现货到 2000 美元提醒我")
    assert not desk and done.answer.startswith("尚未创建。Hyperliquid Testnet")


def test_an_unproven_direction_is_asked_not_guessed(monkeypatch, desk):
    trigger = dict(price=2000, direction="above", quote="2000 美元")
    terms = ORDER_TERMS | dict(trigger=trigger)
    read(monkeypatch, dict(act="new", task="tracking", terms=terms))
    seen = use(
        monkeypatch,
        call("prepare_action", action=ORDER | dict(direction="below")),
        "好",
    )
    done = Chat().say("ETH 到 2000 美元就买 100 美元")
    assert returns(seen)[0]["error"] == "clarification_required" and not desk
    assert "涨到或高于 2000 美元，还是跌到或低于 2000 美元" in done.answer
    assert done.form["direction"] is None


@pytest.mark.parametrize("act", ["cancel", "defer", "discuss"])
def test_also_never_writes_beside_a_message_that_starts_nothing(monkeypatch, desk, act):
    monkeypatch.setattr(agent.intent, "judge", lambda *a: _true())
    read(monkeypatch, dict(act=act, task="none", also=["news"]))
    seen = use(monkeypatch, call("prepare_action", action=NEWS), "好")
    Chat().say("每小时找 ETH 新闻的事")
    assert returns(seen)[0]["held"] and not desk


@pytest.mark.parametrize("act", ["defer", "discuss"])
def test_a_message_that_postpones_or_discusses_never_trades(monkeypatch, desk, act):
    judged = []

    async def judge(*a):
        judged.append(a)
        return True

    monkeypatch.setattr(agent.intent, "judge", judge)
    read(monkeypatch, dict(act=act, task="none", also=["trade"]))
    seen = use(
        monkeypatch, call("prepare_action", action=dict(kind="cancel_all")), "好"
    )
    Chat().say("先别撤单，聊聊")
    assert returns(seen)[0]["held"] and not judged and not desk
