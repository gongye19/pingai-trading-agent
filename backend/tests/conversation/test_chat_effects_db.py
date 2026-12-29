"""Check durable effects of streamed turns separately from their visible replies."""

from app.conversation import agent
from tests.support.http import stream
from tests.support.readings import from_idea, read
from tests.support.streaming import streamed, tool
from tests.support.workspace import op, post


def test_retry_after_interrupted_idea_does_not_start_a_second_job(clients, monkeypatch):
    a, b = clients
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "test", ""))
    request = dict(session_id="ideas", question="比较最近90天BTC和ETH的涨幅")
    idea = dict(
        title="BTC和ETH",
        hypothesis="BTC涨幅更高",
        symbols=["BTC", "ETH"],
        days=90,
        method="比较涨幅",
    )
    check = tool("validate_idea", idea=idea)

    def interrupted():
        # The next model response starts only after the tool has returned.
        yield "正在分析…"
        raise ConnectionError("fixture stream interrupted")

    read(monkeypatch, from_idea(request["question"], idea))
    streamed(monkeypatch, [check], interrupted())
    *_, error = stream(a, "chat", **request)
    assert error["type"] == "error" and error["status"] == 502
    (original,) = op(a)["items"]
    assert original["kind"] == "idea" and original["state"] == "active"
    assert original["session_id"] == request["session_id"]

    # Retry resends the same question in the same session after the error.
    read(monkeypatch, from_idea(request["question"], idea))
    streamed(monkeypatch, [check], ["已收到。"])
    *_, done = stream(a, "chat", **request)
    assert done["type"] == "done"
    assert not op(b)["items"]
    assert [row["id"] for row in op(a)["items"]] == [original["id"]]


def test_explicit_opt_out_blocks_literal_preference_in_later_chats(
    clients, monkeypatch
):
    a, _ = clients
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "test", ""))
    # The suggested text is verbatim. Only the surrounding words deny consent.
    suggestion = dict(kind="preference", body="先讲风险")
    streamed(monkeypatch, [tool("suggest_memory", suggestion=suggestion)], ["好的。"])
    *_, done = stream(
        a, "chat", session_id="once", question="这次报告先讲风险，不要设为长期偏好。"
    )
    assert done["type"] == "done"
    matches = post(a, "memories/search", query="风险")
    streamed(monkeypatch, ["好的。"])
    *_, later = stream(a, "chat", session_id="new", question="报告先讲什么？")
    assert later["type"] == "done"
    assert (done["reply"]["memorySaved"], matches, later["reply"]["recall"]) == (
        None,
        [],
        [],
    )
