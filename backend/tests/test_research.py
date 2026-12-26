import time
from datetime import date, timedelta
from decimal import Decimal
from threading import Event
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import agent, research
from app.contracts import Plan, Reply
from app.main import app
from app.market_data import Bar, MissingData
from app.replay import decision, replay
from app.sandbox import InvalidSignal


def plan(**kw):
    fields = dict(
        name="GOOGL test",
        symbol="GOOGL",
        mode="dsl",
        condition="Down 3%",
        basis="Previous close",
        pct=3,
        direction="drops",
        days=45,
        hold=2,
        amount=100,
        capital=1000,
    )
    return Plan(**(fields | kw))


def python_plan(code="return len(closes)>1 and closes[-1]*100<=closes[-2]*97"):
    return plan(
        mode="python",
        code="def signal(closes):\n    " + code,
        checks=[
            dict(closes=[100, 97], expected=True),
            dict(closes=[100, 98], expected=False),
        ],
    )


def bars():
    def bar(i):
        price = Decimal({120: 97, 121: 95, 123: 105, 159: 95}.get(i, 100))
        return Bar(date(2025, 1, 1) + timedelta(days=i), price, price, price, price)

    return [bar(i) for i in range(160)]


def test_parity_and_execution_clock():
    data = bars()
    r = replay(plan(), data, Event())
    assert r == replay(python_plan(), data, Event())
    run = r["result"]
    assert run["fills"][0] == {"day": 7, "price": 95, "amount": 100}
    assert run["sales"][0]["day"] == 9
    assert run["sales"][0]["price"] == 105
    assert run["pending"]
    assert len(r["recent"]["candles"]) == 30
    assert not decision(
        plan(), data, 119, lambda closes: len(closes) != 100 or closes[-1] != 100
    )
    assert decision(plan(), data, 120, lambda closes: closes[-1] == 97)


def test_no_synthetic_results_on_missing_data_or_cancel():
    with pytest.raises(MissingData):
        replay(plan(), bars()[:42], Event())
    stopped = Event()
    stopped.set()
    with pytest.raises(TimeoutError):
        replay(plan(), bars(), stopped)


@pytest.mark.parametrize(
    "body",
    [
        "import os",
        "return open('file')",
        "return closes.pop()",
        "return 1",
        "return False",
        "while True: pass",
    ],
)
def test_reject_unsafe_or_wrong_code(body):
    with pytest.raises(InvalidSignal):
        agent.verify(Reply(answer="test", plan=python_plan(body)))


def test_dont_turn_days_into_percent():
    with pytest.raises(InvalidSignal):
        agent.verify(Reply(answer="test", plan=plan(condition="高于过去3日均价")))
    with pytest.raises(ValidationError):
        plan(amount=1001)
    with pytest.raises(ValidationError):
        plan(mode="python", code="def signal(closes): return True")


prefix = "/api/v1/research"
headers = {"x-pingai": "workspace"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(research.database, "url", lambda: None)

    async def stub(query):
        return Reply(answer="review", plan=plan() if query.question == "run" else None)

    monkeypatch.setattr(agent, "ask", stub)
    monkeypatch.setattr(agent, "config", lambda: ("glm-test", "dummy", ""))
    monkeypatch.setattr(research, "runs", {})
    with TestClient(app, headers=headers) as c:
        yield c


def test_local_access_and_chat_errors(client, monkeypatch):
    assert client.get(prefix + "/model").json() == {"model": "glm-test"}
    assert (
        client.get(
            prefix + "/model", headers={"origin": "https://example.org"}
        ).status_code
        == 403
    )
    assert client.get(prefix + "/model", headers={"x-pingai": ""}).status_code == 403
    chat = prefix + "/chat"
    assert client.post(chat, json={"question": " "}).status_code == 422
    assert client.post(chat, json={"question": "ask"}).json()["id"] is None

    async def broken(query):
        raise RuntimeError("never return upstream details")

    monkeypatch.setattr(agent, "ask", broken)
    assert "upstream" not in client.post(chat, json={"question": "ask"}).text
    monkeypatch.setattr(agent, "config", lambda: ("glm-test", "", ""))
    assert client.get(prefix + "/model").json() == {"model": None}
    assert client.post(chat, json={"question": "ask"}).status_code == 503


def propose(client):
    key = client.post(prefix + "/chat", json={"question": "run"}).json()["id"]
    return prefix + "/runs/" + key


def test_confirmation_owner_idempotence_and_expiration(client, monkeypatch):
    calls = []

    def history(symbol):
        calls.append(symbol)
        return bars()

    monkeypatch.setattr(research, "history", history)
    path = propose(client)
    assert client.get(path).json()["status"] == "Draft"
    assert not calls
    with TestClient(app, headers=headers) as other:
        for operation in (other.get, other.post, other.delete):
            assert operation(path).status_code == 404
    client.post(path)
    client.post(path)
    for _ in range(100):
        result = client.get(path).json()
        if result["status"] != "Running":
            break
        time.sleep(0.01)
    assert result["status"] == "Completed"
    assert result["result"]["fills"]
    assert calls == ["GOOGL"]
    assert client.delete(path).json()["status"] == "Completed"
    research.runs[UUID(path.split("/")[-1])].expires = 0
    assert client.post(path).status_code == 404


def test_cancel_during_io(client, monkeypatch):
    gate = Event()
    monkeypatch.setattr(research, "history", lambda symbol: gate.wait(1) and bars())
    path = propose(client)
    client.post(path)
    assert client.delete(path).json()["status"] == "Cancelled"
    gate.set()
    assert client.post(path).json()["status"] == "Cancelled"
    assert "result" not in client.get(path).json()


def test_ambiguous_reference_does_not_authorize_a_default():
    reply = Reply(answer="review", plan=plan())
    chat = agent.Chat(question="Google每次下跌3%就买，回测一下")
    assert agent.clarify(chat, reply).plan is None
    assert (
        agent.clarify(
            agent.Chat(question="和前收比", history=[(chat.question, "reference?")]),
            reply,
        ).plan
        == reply.plan
    )


def test_incomplete_history_has_no_returns(client, monkeypatch):
    monkeypatch.setattr(research, "history", lambda symbol: [])
    path = propose(client)
    client.post(path)
    for _ in range(100):
        result = client.get(path).json()
        if result["status"] != "Running":
            break
        time.sleep(0.01)
    assert result["status"] == "Needs data"
    assert "result" not in result


def test_dsl_skips_monty_and_python_never_falls_back(monkeypatch):
    def unavailable(**kwargs):
        raise RuntimeError("Monty unavailable")

    monkeypatch.setattr("app.sandbox.Monty", unavailable)
    assert replay(plan(), bars(), Event())["result"]["fills"]
    with pytest.raises(RuntimeError, match="Monty unavailable"):
        replay(python_plan(), bars(), Event())


def test_signal_signature_rejects_annotations():
    python = python_plan()
    python.code = python.code.replace("signal(closes):", "signal(closes) -> bool:")
    with pytest.raises(InvalidSignal, match="annotations"):
        agent.verify(Reply(answer="test", plan=python))
