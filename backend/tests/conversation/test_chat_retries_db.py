from tests.support.models import call
from tests.support.readings import by_question
from tests.support.workspace import command, model, op, post, prepare


def test_repeated_signal_preserves_paused_state(clients, monkeypatch):
    a, _ = clients
    action = prepare(
        kind="alert", symbol="ETH", direction="below", threshold=1900, lasts="24h"
    )
    trigger = dict(
        price=1900, direction="below", direction_quote="跌到 1900", quote="跌到 1900"
    )
    terms = dict(symbols=[dict(ticker="ETH", quote="ETH")], trigger=trigger)
    by_question(
        monkeypatch,
        {"ETH 跌到 1900 提醒我": dict(act="new", task="alert", terms=terms)},
    )

    def request():
        model(monkeypatch, action, "ok")
        (item,) = post(a, "chat", session_id="test", question="ETH 跌到 1900 提醒我")[
            "actions"
        ]
        return item

    first = request()
    assert first["result"]["expiresAt"] and request() == first
    paused = command(a, first, "pause")
    assert request() == paused
    assert len(op(a)["items"]) == 1


def test_memory_replay_and_exclusions(clients, monkeypatch):
    a, _ = clients

    def save(q, body):
        pref = dict(body=body, kind="preference")
        model(monkeypatch, call("suggest_memory", suggestion=pref), "received")
        return post(a, "chat", session_id="m", question=q)["memorySaved"]

    for q in ("不要长期记住美元", "只在这次用美元", "本次用美元", "请记住密码用美元"):
        assert save(q, "美元") is None
    assert save("记住我偏好人民币", "美元") is None
    assert not post(a, "memories/search", query="")
    first = save("请记住我偏好美元", "我偏好美元")
    assert first and first == save("请记住我偏好美元", "我偏好美元")
    assert len(post(a, "memories/search", query="")) == 1
