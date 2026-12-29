"""#14 through the chat route: a model that picks prepare_action for a watch the person
declined creates nothing; a reminder that only declines buying still starts."""

import pytest

from tests.support.readings import read
from tests.support.workspace import model, op, post, prepare

ALERT = prepare(kind="alert", symbol="ETH", direction="below", threshold=1900)


@pytest.mark.parametrize(
    "question",
    [
        "不要帮我创建ETH跌到1900的提醒，只解释含义。",
        "Do not create an alert when ETH falls below $1900.",
        "不要跟踪 ETH 到 1900 的条件。",
        "ETH 跌到 1900 的提醒是什么意思？",
    ],
)
def test_declined_watch_is_not_created(clients, monkeypatch, question):
    a, _ = clients
    model(monkeypatch, ALERT, "No action.")
    reply = post(a, "chat", session_id="x", question=question)
    assert not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not op(a)["trades"]


def test_reminder_that_declines_buying_still_starts(clients, monkeypatch):
    a, _ = clients
    model(monkeypatch, ALERT, "Watching ETH.")
    trigger = dict(
        price=1900, direction="below", direction_quote="跌到 1900", quote="跌到 1900"
    )
    symbols = [dict(ticker="ETH", quote="ETH")]
    terms = dict(symbols=symbols, trigger=trigger)
    read(monkeypatch, dict(act="new", task="alert", terms=terms))
    reply = post(a, "chat", session_id="x", question="提醒我 ETH 跌到 1900，不要买")
    (item,) = op(a)["items"]
    assert item["kind"] == "alert" and item["state"] == "active"
    assert "side" not in item["spec"] and not op(a)["trades"]
    assert [x["id"] for x in reply["actions"]] == [item["id"]]
