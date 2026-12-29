"""Only the user's chosen evaluation window may reach the experiment queue."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.automation import work
from app.contracts import Plan
from app.experiments.replay import replay
from app.market import market_data
from tests.support.http import stream
from tests.support.models import bars, call, feed, plan, returns
from tests.support.readings import read
from tests.support.streaming import streamed, tool
from tests.support.workspace import model, op, post, wait_for_job

RULE = "回测 GOOGL 较前收跌3%买100美元，持有7天，本金1000美元。"
VIEW = "验证一下 GOOGL 的涨幅能否跑赢 SPY。"
IDEA = dict(
    title="Relative return",
    hypothesis="GOOGL outperformed SPY",
    symbols=["GOOGL", "SPY"],
    method="Compare returns over the selected window.",
)
# What a correct reading of RULE and VIEW holds; the period is added per test.
RULE_TERMS = dict(
    symbols=[dict(ticker="GOOGL", quote="GOOGL")],
    side=dict(side="long", quote="买"),
    entry=dict(rule="跌3%", direction="drops", pct=3, quote="跌3%"),
    basis=dict(kind="previous_close", quote="较前收"),
    amount=dict(value=100, unit="usd", quote="买100美元"),
    hold=dict(sessions=7, quote="持有7天"),
    capital=dict(usd=1000, quote="本金1000美元"),
)
VIEW_TERMS = dict(
    symbols=[dict(ticker="GOOGL", quote="GOOGL")],
    benchmark=dict(ticker="SPY", quote="SPY"),
    hypothesis=dict(text="GOOGL 跑赢 SPY", quote="GOOGL 的涨幅能否跑赢 SPY"),
)


def reading(kind, act="new", window=None):
    terms = dict(RULE_TERMS if kind == "backtest" else VIEW_TERMS)
    if window:
        terms["window"] = dict(days=window[0], quote=window[1])
    task = "strategy" if kind == "backtest" else "idea"
    return dict(act=act, task=task, terms=terms)


def start_call(kind, days):
    if kind == "idea":
        return call("validate_idea", idea=IDEA | dict(days=days))
    return call("propose_strategy", plan=plan(days=days, hold=7).model_dump())


def attempt(a, monkeypatch, kind, question, days, read_as=None, session="here"):
    if read_as:
        read(monkeypatch, read_as)
    prices = Mock(side_effect=feed(bars))
    monkeypatch.setattr(market_data, "series", prices)
    seen = model(monkeypatch, start_call(kind, days), "收到。")
    reply = post(a, "chat", session_id=session, question=question)
    assert not reply["approval"] and not op(a)["trades"]
    return reply, returns(seen), prices


def no_start(a, reply, results, prices):
    assert not reply["id"] and not reply["actions"]
    assert not op(a)["items"] and not work.claim()
    prices.assert_not_called()
    assert results and isinstance(results[0], dict) and results[0].get("held")
    assert results[0]["error"] in ("clarification_required", "policy_blocked")


@pytest.mark.parametrize(
    "kind,question,days,window",
    [
        ("backtest", RULE, 7, None),
        ("backtest", RULE + "时间你来定。", 30, None),
        ("backtest", RULE + "近90天，改为近14天。", 90, (14, "改为近14天")),
        ("backtest", RULE + "近两个月。", 30, (60, "近两个月")),
        ("idea", VIEW + "时间你来定。", 30, None),
        ("idea", VIEW + "按默认。", 30, None),
        ("idea", VIEW + "只看过去两个月。", 30, (60, "过去两个月")),
        ("idea", VIEW + "过去一年。", 90, (365, "过去一年")),
    ],
    ids=[
        "holding",
        "delegated",
        "correction",
        "months",
        "choose",
        "default",
        "two-months",
        "year",
    ],
)
def test_missing_or_mismatched_period_stops_before_market_access(
    clients, monkeypatch, kind, question, days, window
):
    a, _ = clients
    read_as = reading(kind, window=window)
    no_start(a, *attempt(a, monkeypatch, kind, question, days, read_as))


@pytest.mark.parametrize(
    "kind,question,read_as",
    [
        ("backtest", RULE + "只是举例，过去30天，暂时不启动。", ("defer", None)),
        ("backtest", RULE + "上次用了30天，这次区间还没确定。", ("new", None)),
        ("idea", VIEW + "过去30天，暂时不启动。", ("defer", (30, "过去30天"))),
        ("idea", VIEW + "上次用了30天，这次还没选时间。", ("new", None)),
    ],
    ids=["example", "previous-backtest", "deferred", "previous-idea"],
)
def test_quoting_a_duration_does_not_override_a_request_to_wait(
    clients, monkeypatch, kind, question, read_as
):
    a, _ = clients
    act, window = read_as
    reply, results, prices = attempt(
        a, monkeypatch, kind, question, 30, reading(kind, act, window)
    )
    no_start(a, reply, results, prices)
    if act == "defer":
        assert reply["answer"].startswith("好的，先不开始。")


@pytest.mark.parametrize("kind", ["idea", "backtest"])
@pytest.mark.parametrize("where", ["same", "different", "intervening", "options"])
def test_confirmation_belongs_to_the_offered_draft(clients, monkeypatch, kind, where):
    a, b = clients
    # The server records an offer only through offer_terms; a question in text
    # offers nothing.
    read(monkeypatch, reading(kind))
    offer = call("offer_terms", terms=dict(window=dict(days=45)))
    if where == "options":
        offer = "想看过去45天还是过去90天？"
    model(monkeypatch, offer)
    session = "elsewhere" if where == "different" else "here"
    asked = post(
        a, "chat", session_id=session, question=VIEW if kind == "idea" else RULE
    )
    if where == "options":
        assert asked["answer"].endswith("还缺：回测区间。")
    else:
        assert (
            asked["answer"].startswith("请确认")
            and "过去 45 天（建议）" in asked["answer"]
        )
    if where == "intervening":
        # The pending confirmation is bound to the draft version, not to the
        # previous message: an unrelated question in between does not void it.
        read(monkeypatch, dict(act="discuss"))
        model(monkeypatch, "Alphabet。")
        assert post(a, "chat", session_id="here", question="GOOGL 是什么？")["answer"]
    task = "idea" if kind == "idea" else "strategy"
    reply, results, prices = attempt(
        a, monkeypatch, kind, "确认。", 45, dict(act="confirm", task=task)
    )
    if where in ("different", "options"):
        no_start(a, reply, results, prices)
        return
    (result,) = results
    uid = post(a, "identity")["id"]
    job = wait_for_job(work.claim)
    assert job and str(job["owner"]) == uid and job["session_id"] == "here"
    assert job["spec"]["days"] == 45 and str(job["id"]) == result["id"]
    assert not work.claim() and not op(b)["items"]
    if kind == "backtest":
        assert job["kind"] == "experiment" and reply["id"] == result["id"]
        assert job["spec"]["hold"] == 7
    else:
        assert job["kind"] == "idea" and reply["actions"][0]["id"] == result["id"]


def test_question_on_idea_is_the_user_text_not_the_generated_title(
    clients, monkeypatch
):
    a, _ = clients
    question = VIEW + "最近两个月，就按这个窗口开始。"
    read_as = reading("idea", window=(60, "最近两个月"))
    reply, results, _ = attempt(a, monkeypatch, "idea", question, 60, read_as)
    (row,) = op(a)["items"]
    assert row["id"] == results[0]["id"] == reply["actions"][0]["id"]
    assert row["question"] == question and row["spec"]["days"] == 60


@pytest.mark.parametrize(
    "question,quotes,kept",
    [
        (
            "过去90天 GOOGL 收盘每跌3%买100美元，一直持有到现在，不要改成持有一天。",
            ("过去90天", "买", "每跌3%", "买100美元", "一直持有到现在"),
            "每笔一直持有到回测结束",
        ),
        (
            "Backtest GOOGL over 90 days, buy $100 on 3% dips and hold until today.",
            ("over 90 days", "buy", "3% dips", "$100", "hold until today"),
            "keep every position to the end of the test",
        ),
    ],
)
def test_holding_until_today_is_never_cut_short(
    clients, monkeypatch, question, quotes, kept
):
    a, _ = clients
    window, side, entry, amount, hold = quotes
    terms = dict(
        symbols=[dict(ticker="GOOGL", quote="GOOGL")],
        window=dict(days=90, quote=window),
        side=dict(side="long", quote=side),
        entry=dict(rule=entry, direction="drops", pct=3, quote=entry),
        amount=dict(value=100, unit="usd", quote=amount),
        hold=dict(to_end=True, quote=hold),
    )
    read_as = dict(act="new", task="strategy", terms=terms)
    reply, results, prices = attempt(a, monkeypatch, "backtest", question, 90, read_as)
    no_start(a, reply, results, prices)
    # The server states the hold it kept and what it still needs.
    assert kept in reply["answer"] and "1 " not in reply["answer"]


def ma_data():
    # Enough history for the Python signal warm-up and two qualifying days.
    data = bars()
    data = [
        replace(data[0], day=data[0].day - timedelta(days=i)) for i in range(40, 0, -1)
    ] + data
    data[-39] = replace(data[-39], close=Decimal("94"), low=Decimal("94"))
    data[-38] = replace(data[-38], close=Decimal("94"), low=Decimal("94"))
    return data


FIRST = "过去 90 天，Google每次下跌3%就买100美元，测试这个策略"
FIRST_TERMS = dict(
    symbols=[dict(ticker="GOOGL", quote="Google")],
    window=dict(days=90, quote="过去 90 天"),
    side=dict(side="long", quote="就买"),
    entry=dict(rule="每次下跌3%", direction="drops", pct=3, quote="下跌3%"),
    amount=dict(value=100, unit="usd", quote="买100美元"),
)


@pytest.mark.parametrize("hold", [5, 90])
@pytest.mark.parametrize("structured", [False, True])
def test_confirm_ma_backtest(clients, monkeypatch, hold, structured):
    a, b = clients
    terms = "相对过去10天均价，买入后不卖出。初始资金10000吧"
    read(
        monkeypatch,
        dict(act="new", task="strategy", terms=FIRST_TERMS),
        dict(
            act="update",
            task="strategy",
            terms=dict(
                basis=dict(kind="sma", sessions=10, quote="过去10天均价"),
                hold=dict(to_end=True, quote="买入后不卖出"),
                capital=dict(usd=10000, quote="初始资金10000"),
            ),
        ),
        dict(act="confirm", task="strategy"),
    )
    model(monkeypatch, "请确认基准、持有期和初始资金。")
    first = post(a, "chat", session_id="here", question=FIRST)["answer"]
    assert first.endswith("还缺：持有方式、本金、基准价。")
    # Whether today's close is in the mean is suggested, never assumed.
    suggestion = dict(basis=dict(kind="sma", sessions=10, include_today=True))
    model(monkeypatch, call("offer_terms", terms=suggestion))
    recap = post(a, "chat", session_id="here", question=terms)["answer"]
    assert "较 10 日均价（含当日收盘）（建议）跌 3% 时买入" in recap
    assert "每笔一直持有到回测结束（按 90 个交易日上限计" in recap
    proposed = plan(
        days=90,
        hold=hold,
        capital=10000,
        amount=100,
        mode="python",
        condition="收盘价低于含当日的10日均价至少3%",
        code=(
            "def signal(closes): return len(closes)>=10 and "
            "closes[-1]*1000 <= sum(closes[-10:])*97"
        ),
        checks=[
            dict(closes=[100] * 9 + [95], expected=True),
            dict(closes=[100] * 10, expected=False),
        ],
    )
    data = ma_data()
    prices = Mock(side_effect=feed(data))
    monkeypatch.setattr(market_data, "series", prices)
    spec = proposed.model_dump()
    if structured:
        spec = proposed.model_dump(exclude={"code", "checks"}) | {
            "mode": "dsl",
            "basis": {"sessions": 10, "include_today": True},
        }
    seen = model(monkeypatch, call("propose_strategy", plan=spec), "收到。")
    reply = post(a, "chat", session_id="here", question="确认")
    # A shorter hold, or a script whose percentage the server cannot check
    # against the stated 3%, is not the confirmed draft.
    if hold == 5 or not structured:
        no_start(a, reply, returns(seen), prices)
        assert "尚未开始" in reply["answer"]
        return
    item = wait_for_job(work.claim)
    assert item and str(item["id"]) == reply["id"] == returns(seen)[0]["id"]
    assert item["kind"] == "experiment" and not work.claim()
    assert str(item["owner"]) == post(a, "identity")["id"]
    path = f"/api/v1/runs/{reply['id']}"
    assert a.get(path).status_code == 200 and b.get(path).status_code == 404
    assert not op(a)["trades"]
    prices.assert_called_once()
    result = replay(Plan(**item["spec"]), data)["result"]
    assert len(seen) == 2
    assert result == replay(proposed, data)["result"]
    assert result["open"] >= 2 and not result["sales"] and result["drawdown"] > 0


def test_no_repeated_backtest_tool_after_window_refusal(clients, monkeypatch):
    a, _ = clients
    step = call("propose_strategy", plan=plan(days=90, hold=90).model_dump())
    seen = model(monkeypatch, step, "请确认回测区间？")
    reply = post(a, "chat", session_id="here", question="确认")
    assert "propose_strategy" in seen.offered[0]
    assert "propose_strategy" not in seen.offered[1]
    assert not reply["id"] and not work.claim()


@pytest.mark.parametrize("hold", [5, 90])
@pytest.mark.parametrize("reply", ["确认", "过去90天"])
@pytest.mark.parametrize("basis_reply", [False, True])
def test_hold_indefinitely_followup_in_chat(
    clients, monkeypatch, hold, reply, basis_reply
):
    monkeypatch.setattr(
        "app.conversation.agent.config", lambda: ("fixture", "configured", "")
    )
    a, b = clients
    first = "过去 90 天，google每次下跌 3%，就买入 100 美元 测试下这个策略"
    stated = dict(
        symbols=[dict(ticker="GOOGL", quote="google")],
        window=dict(days=90, quote="过去 90 天"),
        side=dict(side="long", quote="买入"),
        entry=dict(rule="每次下跌 3%", direction="drops", pct=3, quote="下跌 3%"),
        amount=dict(value=100, unit="usd", quote="100 美元"),
    )
    later = dict(
        hold=dict(to_end=True, quote="一直持有"),
        capital=dict(usd=10000, quote="初始资金10000"),
    )
    basis = dict(kind="previous_close", quote="前一交易日收盘价")
    final = (
        dict(act="confirm", task="strategy")
        if reply == "确认"
        else dict(
            act="update",
            task="strategy",
            terms=dict(window=dict(days=90, quote="过去90天")),
        )
    )
    readings = [
        dict(act="new", task="strategy", terms=stated),
        dict(act="update", task="strategy", terms=later),
    ]
    if basis_reply:
        readings.append(dict(act="update", task="strategy", terms=dict(basis=basis)))
    read(monkeypatch, *readings, final)
    model(monkeypatch, "按前收计算，每笔持有多久？初始资金多少？")
    post(a, "chat", session_id="here", question=first)
    if basis_reply:
        model(monkeypatch, "从哪个价格算起？前一日收盘价还是当日开盘价？")
        asked = post(
            a, "chat", session_id="here", question="每笔买入后一直持有，初始资金10000吧"
        )
        assert asked["answer"].endswith("还缺：基准价。")
        model(monkeypatch, "确认吗？")
        recap = post(a, "chat", session_id="here", question="相对前一交易日收盘价。")
    else:
        offered = call("offer_terms", terms=dict(basis=dict(kind="previous_close")))
        model(monkeypatch, offered)
        recap = post(
            a, "chat", session_id="here", question="每笔买入后一直持有，初始资金10000吧"
        )
    assert recap["answer"].startswith("请确认回测条款：GOOGL，回测过去 90 天")
    prices = Mock(side_effect=feed(bars))
    monkeypatch.setattr(market_data, "series", prices)
    spec = plan(days=90, hold=hold, capital=10000).model_dump()
    streamed(monkeypatch, [tool("propose_strategy", plan=spec)], ["收到。"])
    events = stream(a, "chat", session_id="here", question=reply)
    assert events[-1]["type"] == "done"
    r = events[-1]["reply"]
    assert not r["approval"] and not op(a)["trades"]
    if hold == 5 or reply != "确认":
        # Restating a term is not a confirmation: the server asks again.
        assert not r["id"] and not work.claim()
        prices.assert_not_called()
        if reply != "确认":
            assert r["answer"].startswith("请确认回测条款")
        else:
            assert "尚未开始" in r["answer"]
        return
    assert [e["status"] for e in events if e.get("action") == "start_backtest"] == [
        "start",
        "done",
    ]
    job = wait_for_job(work.claim)
    assert str(job["id"]) == r["id"] and not work.claim()
    assert job["spec"]["hold"] == job["spec"]["days"] == 90
    assert b.get(f"/api/v1/runs/{r['id']}").status_code == 404
