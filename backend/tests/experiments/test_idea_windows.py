"""An Idea has one selected window. No provider calls or exchange writes."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.conversation import agent, idea_window, reads
from app.experiments import ideas
from app.market.market_data import Bar
from tests.support.models import call, feed, returns, scripted, use

IDEA = dict(
    title="Biotech",
    hypothesis="XBI rose",
    symbols=["XBI"],
    method="Total return of XBI over the selected window",
)


def test_missing_period_asks_then_accepts_a_specific_offer(monkeypatch):
    started = []

    def start(owner, spec, session, source):
        assert source == question
        started.append(spec)
        return {"kind": "idea", "id": "i"}, True

    monkeypatch.setattr(agent.work, "start_idea", start)
    monkeypatch.setattr(agent.work, "public", lambda row: row)
    question = "帮我验证生物科技板块有没有上涨"
    ask = "建议验证近 60 天，可以吗？"
    idea = IDEA | {"days": 60}
    for quote in ("", "近 60 天", "生物科技"):
        seen = use(
            monkeypatch, call("validate_idea", idea=idea, window_quote=quote), ask
        )
        result = asyncio.run(agent.ask(question, [], owner="u", session="s"))
        assert returns(seen)[0]["error"] == "clarification_required"
        assert not result.actions and not started
    use(
        monkeypatch, call("validate_idea", idea=idea, window_quote="按建议"), "已开始。"
    )
    asyncio.run(agent.ask("按建议", [(question, ask)], owner="u", session="s"))
    assert started == [idea]


@pytest.mark.parametrize(
    "question,days,quote,allowed",
    [
        ("验证跌 5% 后持有 3 天", 3, "", False),
        ("验证跌 5% 后持有 3 天", 3, "3 天", False),
        ("hold for 3 days over the last 90 days", 3, "3 days", False),
        ("hold for 3 days over the last 90 days", 90, "", True),
        ("过去三个月验证跌 5% 后持有 3 天", 90, "过去三个月", True),
        ("改成 14 天", 30, "14 天", False),
        ("改成 14 天", 14, "14 天", True),
        ("改成 14 天", 14, "改成 14 天", True),
        ("过去三个月", 90, "三个月", True),
        ("use the default", 90, "default", False),
        ("use the default", 30, "default", False),
        ("你来定", 30, "", False),
        ("过去三个月", 30, "三个月", False),
        ("回测周期为30天", 30, "", True),
        ("过去十二周", 84, "", True),
        ("过去两年", 720, "两年", False),
        ("过去两年", 730, "两年", True),
        ("over the last three months", 90, "three months", True),
        ("over the last 2 years", 365, "2 years", False),
        ("over the last 2 years", 730, "2 years", True),
        ("过去120天", 20, "20天", False),
        ("过去120天", 120, "20天", False),
        ("每隔7天买入，回测一下", 7, "7天", False),
        ("rebalance every 30 days", 30, "", False),
        ("用30日均线回测", 30, "", False),
        ("backtest a 20-day moving average for 3 months", 90, "", True),
        ("回测近90天，每周买入，持仓7天", 90, "", True),
        ("回测近90天，每7天买入，持仓7天", 7, "7天", False),
        ("近30或90天", 90, "90天", False),
        ("过去30天还是三个月", 30, "30天", False),
        ("改为90天吗？", 90, "", False),
        ("不要改为近90天", 90, "近90天", False),
        ("过去1.5个月", 150, "", False),
        ("last 45 days", 45, "", True),
        (
            "Backtest the last 180 days, hold two days. Do not publish or trade.",
            180,
            "180 days",
            True,
        ),
        (
            "Past 365 days, 20-day simple moving average. "
            "No live orders or publication.",
            365,
            "365 days",
            True,
        ),
        ("Backtest 30 or 60 days. Do not trade.", 60, "60 days", False),
        (
            "Do not run the 90 day backtest. No live orders or publication.",
            90,
            "",
            False,
        ),
        ("Do not publish or backtest over 90 days.", 90, "", False),
        ("last 45 days", 30, "30 days", False),
        # A comparison bar is a rule input; real second windows still refuse.
        (
            "做一份 BTC 策略回测。最近180天，日收盘比前一天跌4%就做多，持有3天，"
            "初始150美元，每笔15美元。现在开始回测。",
            180,
            "最近180天",
            True,
        ),
        ("最近90天，收盘比上一日涨2%就买入，现在开始回测", 90, "最近90天", True),
        ("回测近60天，收盘价比3天前低5%就买", 60, "近60天", True),
        ("回测近60天，若一天前大跌则买入", 60, "近60天", True),
        ("last 90 days, buy when the close is 3% below a day ago", 90, "", True),
        ("last 90 days, buy when it closes lower than 2 days earlier", 90, "", True),
        ("最近180天，比前一天跌4%就做多，等我确认再回测", 180, "最近180天", False),
        ("最近180天和最近90天，比前一天跌4%就做多", 180, "最近180天", False),
        ("近90天收益比前30天高就做多", 90, "近90天", False),
        ("最近180天或90天，比前一天跌4%就做多", 180, "最近180天", False),
        ("从180天前开始回测", 180, "", True),
        ("最近180天，比前一天涨3%，下一天开盘买15美元", 180, "最近180天", True),
        ("最近180天，比前一天涨3%，下一天开盘买15美元", 1, "下一天", False),
    ],
)
def test_window_choice(question, days, quote, allowed):
    assert agent.chosen_window(reads.Deps(question), days, quote) is allowed


@pytest.mark.parametrize(
    "offer,question,days,quote,allowed",
    [
        ("", "确认", 30, "确认", False),
        ("", "继续", 90, "过去90天", False),
        ("已回测过去30天。", "可以", 30, "", False),
        ("已回测过去30天。建议验证另一策略。", "好", 30, "", False),
        ('{"plan": {"condition": "建议用近30天"}}', "好", 30, "", False),
        ("不建议用近30天。", "好", 30, "", False),
        ("用近30天回测吗？", "可以", 30, "", True),
        ("建议验证近30天还是60天？", "好", 30, "好", False),
        ("建议验证近30天。", "等一下", 30, "", False),
        ("建议验证近30天。", "按你推荐的来", 30, "", True),
        ("建议验证近30天。", "确认", 120, "确认", False),
        ("建议验证近30天。", "确认", 30, "近30天", True),
        ("建议验证近30天。", "改为近两周", 14, "两周", True),
        ("建议持有30天。", "可以", 30, "", False),
        ("I suggest the last 3 months.", "Yes", 90, "Yes", True),
        ("I suggest the last 3 months.", "Yes", 30, "", False),
        ("I suggest 30 or 60 days.", "OK", 60, "", False),
        (
            "过去10天均价。请回复“确认”，我就按以上方式启动 90 天回测。",
            "确认",
            90,
            "90 天",
            True,
        ),
        (
            "过去10天均价。请回复“确认”，我就按以上方式启动 90 天回测。",
            "确认",
            10,
            "10天",
            False,
        ),
        ("请回复**“确认”**，我将启动**90天回测**。", "确认", 90, "确认", True),
        ("过去10天的均价。建议回测90天。", "确认", 90, "", True),
        ("请回复确认，我会启动90天回测。或者选30天。", "确认", 90, "", False),
        ("30或90天。请回复确认，我会启动90天回测。", "确认", 90, "", False),
        ("请回复确认，我会启动90天回测。先不启动。", "确认", 90, "", False),
        ("请回复确认，我会启动90天回测。", "确认", 90, "10天", False),
        ("请回复确认，我会启动90天回测。", "暂不启动", 90, "", False),
    ],
)
def test_consent_requires_the_last_reply_to_offer_one_window(
    offer, question, days, quote, allowed
):
    deps = SimpleNamespace(
        question=question, window_offer=offer, prior_questions=("验证过去90天",)
    )
    assert agent.chosen_window(deps, days, quote) is allowed


def test_correction_overrides_prior_choice():
    deps = reads.Deps("改成 14 天", prior_questions=("过去 90 天",))
    assert not agent.chosen_window(deps, 90, "过去 90 天")
    assert agent.chosen_window(deps, 14, "14 天")


@pytest.mark.parametrize("days", [1, 7, 14, 30, 90, 365, 1095])
def test_one_pass_uses_every_completed_day(monkeypatch, days):
    today = datetime.now(UTC).date()

    def bar(i):
        value = Decimal(1200 - i)
        return Bar(today - timedelta(days=i), value, value, value, value)

    bars = [bar(i) for i in range(1100, -1, -1)]
    monkeypatch.setattr(reads.market_data, "series", feed(bars))
    finding = dict(
        verdict="supported", summary="XBI rose.", figures=[], period=f"{days}d"
    )
    model, seen = scripted(
        call("price_history", symbol="XBI"),
        call("analyze", code="[len(XBI), XBI[0], XBI[-1]]", series=["XBI"]),
        call("final_result", **finding),
    )
    monkeypatch.setattr(ideas, "checker", lambda: ideas.build(model))
    result, title, _ = ideas.run(
        dict(spec=IDEA | {"days": days}, owner="u", session_id="s")
    )
    assert title == "Idea · Biotech · supported"
    assert len(seen) == 3 and json.loads(seen[0][0].parts[-1].content)["days"] == days
    assert returns(seen)[-1]["result"] == [days, 1200 - days, 1199]
    assert "recent" not in result and "recentError" not in result
    assert result["period"] == f"{days}d" and result["reads"] == 2


def test_windowed_reads_refuse_unrequested_history(monkeypatch):
    ctx = SimpleNamespace(deps=reads.Deps("q", "u", "s", window=14))
    for fn, kw in (
        (reads.price_history, dict(symbol="XBI", days=30)),
        (reads.price_history, dict(symbol="XBI", days=7)),
        (reads.candles, dict(coin="ETH", interval="1d", bars=15)),
        (reads.funding_history, dict(coin="ETH", hours=15 * 24)),
        (reads.crypto_sentiment, dict(days=90)),
    ):
        out = asyncio.run(fn(ctx, **kw))
        assert out["error"] == "policy_blocked" and "last 14 days" in out["detail"]
    assert ctx.deps.calls == 0 and not ctx.deps.reads


def test_missing_data_does_not_fall_back_to_thirty_days(monkeypatch):
    monkeypatch.setattr(reads.market_data, "series", feed([]))
    ctx = SimpleNamespace(deps=reads.Deps("q", window=90))
    result = asyncio.run(reads.price_history(ctx, "XBI"))
    assert result["error"] == "data_issue" and "90 days" in result["detail"]
    assert not ctx.deps.series and ctx.deps.calls == 1


def test_unrelated_calculation_cannot_claim_to_use_window_prices():
    ctx = SimpleNamespace(deps=reads.Deps("q", window=90, series={"XBI": [100, 110]}))
    result = asyncio.run(reads.analyze(ctx, "42", series=["XBI"]))
    assert "error" in result


@pytest.mark.parametrize(
    "question,days,quote,allowed",
    [
        ("验证XBI过去90天的涨幅，改成14天", 90, "过去90天", False),
        ("验证XBI过去90天的涨幅，改成14天", 14, "14天", True),
        ("改为近两周", 90, "过去90天", False),
        ("改为近两周", 90, "两周", False),
        ("改为近两周", 14, "两周", True),
        ("先别用默认，等我确认", 30, "默认", False),
        ("不要用默认的30天，改为过去两周", 14, "两周", True),
        ("等我确认", 90, "过去90天", False),
        ("Don't use the default yet", 30, "default", False),
        ("Use 90 days, change it to 2 weeks", 90, "90 days", False),
        ("Use 90 days, change it to 2 weeks", 14, "2 weeks", True),
        ("把 90 天改成 7 天", 90, "", False),
        ("比较XBI近30天还是90天好？", 30, "近30天", False),
        ("先不验证", 30, "先不验证", False),
        ("先确认口径", 90, "过去90天", False),
        ("90天合适吗？", 90, "90天", False),
        ("今天想验证科技行情", 30, "今天", False),
        ("验证持有期为3天的收益", 3, "3天", False),
        ("Verify a holding period of 3 days", 3, "3 days", False),
        ("今天想验证过去三个月，持有期为3天", 90, "三个月", True),
    ],
)
def test_replacement_and_withdrawal_override_the_tool(question, days, quote, allowed):
    deps = reads.Deps(question, prior_questions=("验证过去90天",))
    assert agent.chosen_window(deps, days, quote) is allowed


@pytest.mark.parametrize(
    "text",
    [
        "只是举例，过去30天，暂时不启动。",
        "上次用了30天，这次区间还没确定。",
        "过去30天，暂时不启动。",
        "上次用了30天，这次还没选时间。",
        "举例用过去30天。",
        "上次用过30天。",
        "验证30天，等我确认。",
        "30天只是示例",
        "上次用了30天，这次还没决定",
        "30天只是例子，稍后再定",
        "30 days for example.",
        "Last time we used 30 days.",
        "Use 30 days as an example, do not start.",
        "30 days, postpone the run.",
        "We used a 30-day window previously.",
        "30 days, I haven't picked a window yet.",
        "30 days, not now.",
        "30 days, the window is undecided.",
    ],
)
def test_referenced_or_deferred_window_is_not_consent(text):
    assert not agent.chosen_window(reads.Deps(text), 30, "")
    assert not agent.chosen_window(
        reads.Deps(text), 30, "30天" if "天" in text else "30 days"
    )


@pytest.mark.parametrize(
    "text",
    [
        "上次用了30天，这次明确选45天",
        "Previously we used 30 days. This time use 45 days.",
    ],
)
def test_explicit_replacement_after_reference(text):
    assert agent.chosen_window(reads.Deps(text), 45, "")
    assert not agent.chosen_window(reads.Deps(text), 30, "")


@pytest.mark.parametrize(
    ("text", "days"),
    [
        (
            "Validate an idea over the past 90 days: did Nvidia outperform the "
            "Nasdaq 100? Compare the cumulative returns of NVDA and QQQ over the "
            "same dates.",
            {90},
        ),
        (
            "over the past 365 days. Buy $100 when a daily close is above its 20-day "
            "simple moving average. Enter next open, hold for 5 sessions and exit at "
            "the next open.",
            {365},
        ),
        ("close above the 50-day exponential moving average over 2 years", {730}),
        ("Backtest NVDA over a 90-day window", {90}),
        ("the trend over 30d", {30}),
        ("a day", {1}),
        ("ten days", {10}),
        ("tend and attend", set()),
        (
            "用 Yahoo Finance 的 BTC-USD 做日线回测，最近180天，每当收盘价比前一天涨3%"
            "以上，下一天开盘买15美元，持有一天卖出，初始本金1000美元。只回测。",
            {180},
        ),
        ("第二天开盘买入，回看90天", {90}),
        ("买入之后一天卖出，过去一年", {365}),
        ("最后30天", {30}),
        ("最近1天", {1}),
    ],
)
def test_words_and_indicator_periods_are_not_lookbacks(text, days):
    # "and" is not "an d", "tend" is not "ten d", and an indicator's own period,
    # even with describing words before its name, is not the window.
    assert idea_window.intervals(text) == days


HOLD_OFFER = (
    "基准是10天均价，窗口 90 天，买入后不卖出。持有期设为 90 天，"
    "每日计价，最后一天按收盘价估值。回测窗口是最近 90 个日历日，"
    "大约从 2025-06-15 前后到今天。确认用“持有期 = 90 天”来模拟不卖出吗？"
    "确认后我就开始回测。"
)


@pytest.mark.parametrize(
    "previous,terms,extra,quote,allowed",
    [
        ("回测过去 90 天", "相对过去10天均价，买入后不卖出", "", "确认", True),
        ("回测过去 90 天", "买入后不卖出", "", "过去90天", True),
        ("回测过去 90 天", "买入后不卖出", "", "10天", False),
        ("回测过去 90 天", "买入后不卖出", "还可改为60天。", "", False),
        ("回测过去 90 天", "买入后不卖出", "先不启动。", "", False),
        ("回测过去 90 天", "买入后不卖出，先别跑", "", "", False),
        ("回测过去 90 天", "别跑了，只讨论不卖出", "", "", False),
        ("回测过去 90 天", "换个问题", "", "", False),
        ("回测过去 30 天", "买入后不卖出", "", "", False),
        ("回测过去30天或90天", "买入后不卖出", "", "", False),
        ("", "买入后不卖出", "", "", False),
    ],
)
def test_confirm_holding_requires_matching_user_window(
    previous, terms, extra, quote, allowed
):
    offer = HOLD_OFFER + extra
    deps = reads.Deps(
        "确认", window_offer=offer, history=((previous, ""), (terms, offer))
    )
    assert agent.chosen_window(deps, 90, quote, hold_to_end=True) is allowed
    assert not agent.chosen_window(deps, 90, quote)
    assert not agent.chosen_window(deps, 10, quote, hold_to_end=True)


RECAP = (
    "确认这样回测吗：GOOGL 收盘价较 10 日均价（包含当日收盘价）"
    "下跌 3% 时买入 100 美元，"
    "回测过去 90 天，每笔持有 90 个交易日到期末不卖出，初始资金 10000 美元？"
)


@pytest.mark.parametrize("quote", ["确认", "过去90天", "90天", "过去 90 天", ""])
@pytest.mark.parametrize(
    "offer",
    [
        RECAP,
        "确认回测过去 90 天，10 日均价包含当日收盘价，每笔持有 90 个交易日到期末吗？",
    ],
)
def test_hold_recap_uses_the_chosen_period(quote, offer):
    deps = reads.Deps(
        "确认",
        window_offer=offer,
        history=(
            ("过去 90 天，google每次下跌 3%，就买入 100 美元 测试下这个策略", ""),
            ("相对过去10天均价，买入后不卖出。初始资金10000吧", offer),
        ),
    )
    assert agent.chosen_window(deps, 90, quote, hold_to_end=True)
    for wrong in ("10日", "过去60天", "30天或90天", "90个交易日", "持有90天"):
        assert not agent.chosen_window(deps, 90, wrong, hold_to_end=True)


@pytest.mark.parametrize(
    "terms,offer",
    [
        ("不卖出，先别跑", RECAP),
        ("买入后不卖出", RECAP + "还是用 30 天？"),
        ("买入后不卖出", RECAP.replace("过去 90 天", "过去 30 天")),
        ("买入后不卖出", RECAP.replace("过去 90 天", "一个区间")),
        ("买入后不卖出", RECAP + "是否要排除今天？"),
    ],
)
def test_invalid_hold_recap_cannot_use_original_quote(terms, offer):
    deps = reads.Deps(
        "确认", window_offer=offer, history=(("回测过去90天", ""), (terms, offer))
    )
    assert not agent.chosen_window(deps, 90, "过去90天", hold_to_end=True)


@pytest.mark.parametrize(
    "terms,choice,allowed",
    [
        ("一直持有，初始10000", "相对前一交易日收盘价。", True),
        ("一直持有，先别跑", "相对前一交易日收盘价。", False),
        ("一直持有，初始10000", "换个话题，前收是多少？", False),
        ("每笔持有五天", "前一日收盘价", False),
    ],
)
def test_basis_reply_keeps_only_adjacent_active_terms(terms, choice, allowed):
    offer = "回测过去 90 天，前收跌 3% 买入 100 美元。确认按一直持有到期末执行吗？"
    deps = reads.Deps(
        "确认",
        window_offer=offer,
        history=(
            ("回测过去90天", "持有多久？"),
            (terms, "从哪个价格算起？前收还是当日开盘价？"),
            (choice, offer),
        ),
    )
    assert agent.chosen_window(deps, 90, "过去90天", hold_to_end=True) is allowed
