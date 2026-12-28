"""Only the user's chosen evaluation window may reach the experiment queue."""

from unittest.mock import Mock

import pytest

from app.automation import work
from app.market import market_data
from tests.support.models import bars, call, feed, plan, returns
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
