"""#14: a watch the person declined, or only asked about, is never created, even when
the model picks prepare_action. Reminders that decline a trade still start."""

import asyncio

import pytest

from app.conversation import agent
from tests.support.models import call, use
from tests.support.readings import from_action, read

DECLINED = [
    "英伟达跌5%也不要告诉我",
    "Don’t tell me when NVDA falls 5%",
    "不要帮我创建ETH跌到1900的提醒，只解释含义。",
    "Do not create an alert when ETH falls below $1900.",
    "不要跟踪 ETH 到 1900 的条件。",
    "别帮我盯 ETH 1900",
    "Don't set up a reminder for ETH at 1900",
    "I don't want you to track ETH below 1900",
    "No alert needed, just explain the 1900 level",
    # Only asking what it means.
    "ETH 跌到 1900 的提醒是什么意思？",
    "What does an alert below 1900 mean?",
    "just explain what a 1900 alert would do",
]
KEPT = [
    # A reminder that declines only the trade.
    "提醒我 ETH 跌到 1900，不要买",
    "不要买，ETH 跌到 1900 提醒我",
    "不要买 ETH 跌到 1900 时提醒我",
    "不要开仓，跌到 1900 提醒我",
    "Don't buy, just alert me when ETH drops below 1900",
    "Remind me when ETH falls below 1900 but don't buy",
    "Don't place an order, just watch ETH below 1900",
    "别忘了 ETH 跌到 1900 提醒我",
    "Don't forget to alert me when ETH falls below 1900",
    # Mixed: an explanation or a meaning question plus a request.
    "解释一下 RSI，然后 ETH 跌到 1900 提醒我",
    "这个提醒是什么意思？另外帮我设一个 ETH 1900 的提醒",
    "Alert me if ETH drops below 1900",
]
ALERT = dict(kind="alert", symbol="ETH", direction="below", threshold=1900)


@pytest.mark.parametrize("question", DECLINED)
def test_declined_or_meaning_only_messages_create_no_watch(question):
    assert agent.declined_watch(question)


@pytest.mark.parametrize("question", KEPT)
def test_reminders_that_decline_a_trade_and_mixed_requests_still_run(question):
    assert not agent.declined_watch(question)


def run(monkeypatch, question, action):
    created = []

    def dispatch(owner, a, session, background=False):
        created.append(a.kind)
        return {"id": "watch-1", "kind": a.kind, "state": "active"}

    monkeypatch.setattr(agent.tools, "dispatch", dispatch)
    seen = use(monkeypatch, call("prepare_action", action=action), "OK.")
    asyncio.run(agent.ask(question, [], owner="u", session="s"))
    tool = next(
        p.content
        for m in seen[-1]
        for p in getattr(m, "parts", [])
        if getattr(p, "tool_name", None) == "prepare_action"
        and p.part_kind == "tool-return"
    )
    return created, tool


@pytest.mark.parametrize(
    "action",
    [
        ALERT,
        ALERT | dict(side="buy", usd=100),
        dict(kind="task", query="ETH", source="Hacker News", interval=3600),
    ],
    ids=["watch", "armed-alert", "news-task"],
)
def test_prepare_action_refuses_a_declined_watch_before_creating_it(
    monkeypatch, action
):
    created, tool = run(monkeypatch, DECLINED[0], action)
    assert not created and tool["error"] == "policy_blocked"
    assert "declined" in tool["detail"]


def test_prepare_action_still_starts_a_reminder_that_declines_buying(monkeypatch):
    read(monkeypatch, from_action(KEPT[0], ALERT))
    created, tool = run(monkeypatch, KEPT[0], ALERT)
    assert created == ["alert"] and tool["status"] == "active"


def test_a_reminder_read_as_one_never_gains_the_models_order(monkeypatch):
    read(monkeypatch, from_action(KEPT[0], ALERT))
    created, tool = run(monkeypatch, KEPT[0], ALERT | dict(side="buy", usd=100))
    assert not created and tool["error"] == "clarification_required"
    assert "pending task kind is alert" in tool["detail"]
