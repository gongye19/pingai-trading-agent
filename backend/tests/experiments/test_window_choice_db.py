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


def attempt(a, monkeypatch, kind, question, days, quote=""):
    args = {"window_quote": quote} if quote else {}
    if kind == "idea":
        step = call("validate_idea", idea=IDEA | dict(days=days), **args)
    else:
        step = call(
            "propose_strategy",
            plan=plan(days=days, hold=7).model_dump(),
            **args,
        )
    read = Mock(side_effect=feed(bars))
    monkeypatch.setattr(market_data, "series", read)
    seen = model(monkeypatch, step, "收到。")
    reply = post(a, "chat", session_id="here", question=question)
    assert not reply["approval"] and not op(a)["trades"]
    return reply, returns(seen), read


def no_start(a, reply, results, read):
    assert not reply["id"] and not reply["actions"]
    assert not op(a)["items"] and not work.claim()
    read.assert_not_called()
    assert (
        results
        and isinstance(results[0], dict)
        and results[0].get("error") == "clarification_required"
    )


@pytest.mark.parametrize(
    "kind,question,days,quote",
    [
        ("backtest", RULE, 7, ""),
        ("backtest", RULE + "时间你来定。", 30, ""),
        ("backtest", RULE + "近90天，改为近14天。", 90, ""),
        ("backtest", RULE + "近两个月。", 30, ""),
        ("idea", VIEW + "时间你来定。", 30, "你来定"),
        ("idea", VIEW + "按默认。", 30, "按默认"),
        ("idea", VIEW + "只看过去两个月。", 30, "过去两个月"),
        ("idea", VIEW + "过去一年。", 90, "过去一年"),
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
    clients, monkeypatch, kind, question, days, quote
):
    a, _ = clients
    no_start(a, *attempt(a, monkeypatch, kind, question, days, quote))


@pytest.mark.parametrize(
    "kind,question",
    [
        ("backtest", RULE + "只是举例，过去30天，暂时不启动。"),
        ("backtest", RULE + "上次用了30天，这次区间还没确定。"),
        ("idea", VIEW + "过去30天，暂时不启动。"),
        ("idea", VIEW + "上次用了30天，这次还没选时间。"),
    ],
    ids=["example", "previous-backtest", "deferred", "previous-idea"],
)
def test_quoting_a_duration_does_not_override_a_request_to_wait(
    clients, monkeypatch, kind, question
):
    a, _ = clients
    no_start(a, *attempt(a, monkeypatch, kind, question, 30, "30天"))


@pytest.mark.parametrize("kind", ["idea", "backtest"])
@pytest.mark.parametrize("where", ["same", "different", "intervening", "options"])
def test_confirmation_belongs_to_one_immediately_preceding_offer(
    clients, monkeypatch, kind, where
):
    a, b = clients
    offer = "建议使用过去45天，确认吗？"
    if where == "options":
        offer = "想看过去45天还是过去90天？"
    turns = [
        dict(question=VIEW if kind == "idea" else RULE, answer=offer, model="test")
    ]
    if where == "intervening":
        turns.append(dict(question="GOOGL 是什么？", answer="Alphabet。", model="test"))
    session = dict(
        id="elsewhere" if where == "different" else "here",
        title="Research",
        scope=dict(entry="workspace"),
        turns=turns,
    )
    post(a, "sessions", version=0, sessions=[session], trials=[])
    reply, results, read = attempt(a, monkeypatch, kind, "确认。", 45, "")
    if where != "same":
        no_start(a, reply, results, read)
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
    reply, results, _ = attempt(a, monkeypatch, "idea", question, 60, "最近两个月")
    (row,) = op(a)["items"]
    assert row["id"] == results[0]["id"] == reply["actions"][0]["id"]
    assert row["question"] == question and row["spec"]["days"] == 60


@pytest.mark.parametrize(
    "question",
    [
        "过去90天 GOOGL 收盘每跌3%买100美元，一直持有到现在，不要改成持有一天。",
        "Backtest GOOGL over 90 days, buy $100 on 3% dips and hold until today.",
    ],
)
def test_reject_early_exit_instead_of_asking_for_the_window(
    clients, monkeypatch, question
):
    a, _ = clients
    reply, results, read = attempt(a, monkeypatch, "backtest", question, 90)
    no_start(a, reply, results, read)
    assert "365" in reply["answer"]


@pytest.mark.parametrize("hold", [5, 90])
@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.parametrize("quote", ["确认", "过去90天"])
def test_confirm_ma_backtest(clients, monkeypatch, hold, structured, quote):
    a, b = clients
    offer = (
        "基准是过去 10 天均价，窗口 90 天，买入后不卖出。"
        "持有期设为 90 个交易日。多笔可能同时持有，或者结果有偏差。"
        "请回复“确认”，我就按以上方式启动 90 天回测。"
    )
    if quote == "过去90天":
        offer = (
            "确认这样回测吗：GOOGL 收盘价较 10 日均价（包含当日收盘价）"
            "下跌 3% 时买入 100 美元，"
            "回测过去 90 天，每笔持有 90 个交易日到期末不卖出，初始资金 10000 美元？"
        )
    turns = [
        dict(
            question="过去 90 天，Google每次下跌3%就买100美元，测试这个策略",
            answer="请确认基准、持有期和初始资金。",
            model="test",
        ),
        dict(
            question="相对过去10天均价，买入后不卖出。初始资金10000吧",
            answer=offer,
            model="test",
        ),
    ]
    session = dict(
        id="here", title="Research", scope=dict(entry="workspace"), turns=turns
    )
    post(a, "sessions", version=0, sessions=[session], trials=[])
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
    # Include enough history for the Python signal warm-up and two qualifying days.
    data = bars()
    data = [
        replace(data[0], day=data[0].day - timedelta(days=i)) for i in range(40, 0, -1)
    ] + data
    data[-39] = replace(data[-39], close=Decimal("94"), low=Decimal("94"))
    data[-38] = replace(data[-38], close=Decimal("94"), low=Decimal("94"))
    read = Mock(side_effect=feed(data))
    monkeypatch.setattr(market_data, "series", read)
    spec = proposed.model_dump()
    if structured:
        spec = proposed.model_dump(exclude={"code", "checks"}) | {
            "mode": "dsl",
            "basis": {"sessions": 10, "include_today": True},
        }
    step = call("propose_strategy", plan=spec, window_quote=quote)
    seen = model(monkeypatch, step, "收到。")
    reply = post(a, "chat", session_id="here", question="确认")
    if hold == 5:
        no_start(a, reply, returns(seen), read)
        assert "365" in reply["answer"]
        return
    item = wait_for_job(work.claim)
    assert item and str(item["id"]) == reply["id"] == returns(seen)[0]["id"]
    assert item["kind"] == "experiment" and not work.claim()
    assert str(item["owner"]) == post(a, "identity")["id"]
    path = f"/api/v1/runs/{reply['id']}"
    assert a.get(path).status_code == 200 and b.get(path).status_code == 404
    assert not op(a)["trades"]
    read.assert_called_once()
    result = replay(Plan(**item["spec"]), data)["result"]
    if structured:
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
    terms = "每笔买入后一直持有，初始资金10000吧"
    offer = (
        "确认这样回测吗：GOOGL 较前收跌 3% 就买 100 美元，"
        "回测过去 90 天，每笔一直持有，初始资金 10000 美元？"
    )
    if reply != "确认":
        offer = "尚未开始。请确认要验证多长的历史区间？"
    turns = [
        dict(
            question=first,
            answer="按前收计算，每笔持有多久？初始资金多少？",
            model="test",
        ),
        dict(question=terms, answer=offer, model="test"),
    ]
    if basis_reply:
        turns[-1]["answer"] = (
            "回测过去90天。从哪个价格算起？前一日收盘价还是当日开盘价？"
        )
        turns.append(
            dict(question="相对前一交易日收盘价。", answer=offer, model="test")
        )
    session = dict(
        id="here", title="Research", scope=dict(entry="workspace"), turns=turns
    )
    post(a, "sessions", version=0, sessions=[session], trials=[])
    read = Mock(side_effect=feed(bars))
    monkeypatch.setattr(market_data, "series", read)
    spec = plan(days=90, hold=hold, capital=10000).model_dump()
    streamed(
        monkeypatch,
        [tool("propose_strategy", plan=spec, window_quote="过去90天")],
        ["收到。"],
    )
    events = stream(a, "chat", session_id="here", question=reply)
    assert events[-1]["type"] == "done"
    r = events[-1]["reply"]
    assert not r["approval"] and not op(a)["trades"]
    if hold == 5:
        assert not r["id"] and not work.claim()
        assert "365" in r["answer"]
        read.assert_not_called()
        return
    assert [e["status"] for e in events if e.get("action") == "start_backtest"] == [
        "start",
        "done",
    ]
    job = wait_for_job(work.claim)
    assert str(job["id"]) == r["id"] and not work.claim()
    assert job["spec"]["hold"] == job["spec"]["days"] == 90
    assert b.get(f"/api/v1/runs/{r['id']}").status_code == 404
