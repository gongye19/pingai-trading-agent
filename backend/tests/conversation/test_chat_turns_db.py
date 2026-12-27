"""Two conversations sharing the same workspace, with a paused model response."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from app.conversation import agent
from tests.support.workspace import P, post


def test_concurrent_sessions_stop_and_steer(clients, monkeypatch):
    a, b = clients
    entered, cancelled = Event(), Event()
    seen = {}

    async def ask(question, history, context, owner, session, **kw):
        seen[question] = (history, context.get("interruptedQuestions"))
        if question == "Compare ETH":
            entered.set()
            try:
                await asyncio.sleep(6)
            finally:
                cancelled.set()
        return agent.Deps(question, owner, session, answer=question)

    monkeypatch.setattr(agent, "ask", ask)
    monkeypatch.setattr(agent, "config", lambda: ("test", "fake", ""))
    monkeypatch.setattr(agent, "capacity", lambda: slots)
    slots = asyncio.Semaphore(2)

    def session(name):
        return dict(
            id=name,
            title=name,
            scope={"entry": "workspace"},
            turns=[
                dict(question=name, answer="ok", model="test"),
                dict(
                    question="stale", answer="partial", interrupted=True, model="test"
                ),
            ],
        )

    version = a.get(P + "sessions").json()["version"]
    post(
        a, "sessions", version=version, sessions=[session("A"), session("B")], trials=[]
    )
    token = dict(session_id="A", request_id=str(uuid4()))
    with ThreadPoolExecutor() as pool:
        first = pool.submit(
            a.post,
            P + "chat",
            json=token | {"question": "Compare ETH"},
            headers={"accept": "application/x-ndjson"},
        )
        assert entered.wait(3)
        assert post(a, "chat", session_id="B", question="BTC")["answer"] == "BTC"
        assert seen["BTC"] == ([("B", "ok")], None)
        assert (
            a.post(P + "chat", json=dict(session_id="A", question="race")).status_code
            == 429
        )
        assert not post(b, "chat/stop", **token)["stopped"]
        assert not post(a, "chat/stop", **(token | {"session_id": "B"}))["stopped"]
        assert not cancelled.is_set()
        assert post(a, "chat/stop", **token)["stopped"]
        assert cancelled.is_set()
        assert not post(a, "chat/stop", **token)["stopped"]
        assert "Reply stopped" in first.result(timeout=2).text
    post(
        a,
        "chat",
        session_id="A",
        question="Only last week",
        prior_questions=["Compare ETH", "Include SOL"],
        request_id=str(uuid4()),
    )
    assert seen["Only last week"] == ([("A", "ok")], ["Compare ETH", "Include SOL"])
    # Stop can overtake the original HTTP request. Never run the late request.
    late = dict(session_id="A", request_id=str(uuid4()))
    post(a, "chat/stop", **late)
    assert a.post(P + "chat", json=late | {"question": "late"}).status_code == 409
    assert "late" not in seen
    assert (
        a.post(P + "chat", json={"question": "x", "prior_questions": ["y"]}).status_code
        == 422
    )
