"""The tool may guess a window or quote a choice the user just replaced."""

import pytest

from tests.support.models import call, returns
from tests.support.workspace import model, op, post

BIOTECH = "生物科技会有很大机会"
COMPARE = "比较XBI和SPY过去90天的涨幅"


def check(client, monkeypatch, question, days, quote, prior=(), symbols=("XBI", "SPY")):
    idea = dict(
        title="Market performance",
        hypothesis=f"{symbols[0]} rose",
        symbols=list(symbols),
        method="Compare total returns over the chosen period",
        days=days,
    )
    seen = model(
        monkeypatch, call("validate_idea", idea=idea, window_quote=quote), "收到。"
    )
    reply = post(
        client,
        "chat",
        session_id="idea",
        question=question,
        prior_questions=list(prior),
    )
    return reply, returns(seen)


@pytest.mark.parametrize(
    "question,symbols",
    [
        ("我认为 Anthropic 估值过高", ("AMZN",)),
        (BIOTECH, ("XBI", "SPY")),
        ("我担心这个月的市场", ("SPY",)),
    ],
)
def test_view_alone_does_not_accept_a_proxy_or_default(
    clients, monkeypatch, question, symbols
):
    a, _ = clients
    reply, results = check(a, monkeypatch, question, 30, "", symbols=symbols)
    assert results[0]["error"] == "clarification_required"
    assert not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not op(a)["trades"]


@pytest.mark.parametrize(
    "question,days,quote,prior",
    [
        (COMPARE + "，改成14天", 90, "过去90天", ()),
        ("改为近两周", 90, "过去90天", (COMPARE,)),
        ("先别用默认，等我确认", 30, "默认", (BIOTECH,)),
        ("比较XBI近30天还是90天好？先不要跑", 30, "近30天", ()),
        ("先确认口径，过去90天怎么定义？", 90, "过去90天", ()),
        ("先确认口径", 90, "过去90天", (COMPARE,)),
        ("过去90天合适吗？", 90, "过去90天", (BIOTECH,)),
        ("验证买入后持有期为3天的收益", 3, "3天", ()),
        ("只看持有3天的收益", 3, "3天", ()),
        ("今天想验证生物科技会有很大机会", 30, "今天", ()),
    ],
    ids=[
        "corrected",
        "steered",
        "default-declined",
        "undecided",
        "define-first",
        "pause-after-choice",
        "asking-advice",
        "holding-period",
        "hold",
        "today-is-not-a-lookback",
    ],
)
def test_stale_or_unconfirmed_window_never_starts(
    clients, monkeypatch, question, days, quote, prior
):
    a, _ = clients
    reply, _ = check(a, monkeypatch, question, days, quote, prior)
    assert not op(a)["items"], "A window the user did not choose was queued"
    assert not reply["actions"] and not reply["approval"]


@pytest.mark.parametrize(
    "question,days,quote,prior",
    [
        (COMPARE + "，改成14天", 14, "14天", ()),
        ("改为近两周", 14, "近两周", (COMPARE,)),
        ("按默认", 30, "按默认", ("比较XBI和SPY的涨幅",)),
        (COMPARE, 90, "过去90天", ()),
        ("比较XBI近两周涨幅，持有3天", 14, "近两周", ()),
    ],
)
def test_only_the_selected_window_is_queued(
    clients, monkeypatch, question, days, quote, prior
):
    a, b = clients
    reply, results = check(a, monkeypatch, question, days, quote, prior)
    (item,) = op(a)["items"]
    assert item["id"] == reply["actions"][0]["id"] == results[0]["id"]
    assert item["kind"] == "idea" and item["state"] == "active"
    assert item["spec"]["days"] == days and not op(b)["items"]
