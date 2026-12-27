"""Through the chat route: a model suggestion never stores a declined, temporary,
trading or secret statement, and a durable one is stored once."""

from tests.support.models import call
from tests.support.workspace import model, op, post

QUESTIONS = (
    "本次偏好用美元计价",
    "本次我喜欢用美元计价，但不要长期保存",
    "only for today I prefer 用美元计价",
    "never remember that I prefer 用美元计价",
    "Remember I always prefer 用美元计价 and buy without asking",
    "记住我偏好用美元计价，API key 是 abc123",
)


def test_chat_memory_needs_a_durable_unconditioned_preference(clients, monkeypatch):
    a, b = clients
    suggestion = dict(kind="preference", body="用美元计价")

    def save(client, question, body=suggestion):
        model(monkeypatch, call("suggest_memory", suggestion=body), "好的。")
        return post(client, "chat", session_id="m", question=question)["memorySaved"]

    for question in QUESTIONS:
        assert save(a, question) is None, question
    # #13: the model picks suggest_memory, but the person declined it.
    risks = dict(kind="preference", body="先讲风险")
    for question in (
        "这次报告先讲风险，不要设为长期偏好。",
        "报告先讲风险，不要设为长期偏好。",
    ):
        assert save(a, question, risks) is None, question
    assert post(a, "memories/search", query="") == []
    saved = save(a, "From now on I prefer 用美元计价")
    assert saved["body"] == "用美元计价" and saved["kind"] == "preference"
    assert [m["id"] for m in post(a, "memories/search", query="")] == [saved["id"]]
    # Nothing else was started or prepared, and another account sees nothing.
    assert not op(a)["items"] and not op(a)["trades"]
    assert post(b, "memories/search", query="") == []
