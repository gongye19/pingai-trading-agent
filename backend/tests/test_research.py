from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import agent, database, signals, strategies, worker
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
    r = replay(plan(), data)
    assert r == replay(python_plan(), data)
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


def test_no_synthetic_results_on_missing_data():
    with pytest.raises(MissingData):
        replay(plan(), bars()[:42])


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
    monkeypatch.setattr(database, "url", lambda: None)
    monkeypatch.setattr(agent, "config", lambda: ("glm-test", "dummy", ""))
    with TestClient(app, headers=headers) as c:
        yield c


def test_local_access_and_no_model_without_accounts(client, monkeypatch):
    assert client.get(prefix + "/model").json() == {"model": None}
    assert (
        client.get(
            prefix + "/model", headers={"origin": "https://example.org"}
        ).status_code
        == 403
    )
    assert client.get(prefix + "/model", headers={"x-pingai": ""}).status_code == 403
    chat = prefix + "/chat"
    assert client.post(chat, json={"question": " "}).status_code == 422
    # Plans and tools need an account, so the browser keeps its local demo.
    assert client.post(chat, json={"question": "ask"}).status_code == 503
    monkeypatch.setattr(database, "url", lambda: "configured")
    assert client.get(prefix + "/model").json() == {"model": "glm-test"}
    monkeypatch.setattr(agent, "config", lambda: ("glm-test", "", ""))
    assert client.get(prefix + "/model").json() == {"model": None}
    assert client.post(chat, json={"question": "ask"}).status_code == 503


@pytest.mark.parametrize(
    "history, state, message",
    [
        (lambda s: [], "missing", "Historical data unavailable"),
        (lambda s: bars(), "failed", "Signal rejected"),
    ],
)
def test_worker_never_stores_synthetic_results(monkeypatch, history, state, message):
    job = dict(
        id="job",
        kind="experiment",
        spec=python_plan("return True").model_dump(),
        result={},
        failures=2,
    )
    finished = []
    monkeypatch.setattr(worker.work, "claim", lambda: job)
    monkeypatch.setattr(
        worker.work, "finish", lambda *args, **kw: finished.append((args, kw))
    )
    monkeypatch.setattr(worker.market_data, "history", history)
    assert worker.once()
    ((args, kw),) = finished
    assert args[1] == {} and kw == dict(error=message, terminal=state)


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


def test_dsl_skips_monty_and_python_never_falls_back(monkeypatch):
    def unavailable(**kwargs):
        raise RuntimeError("Monty unavailable")

    monkeypatch.setattr("app.sandbox.Monty", unavailable)
    assert replay(plan(), bars())["result"]["fills"]
    with pytest.raises(RuntimeError, match="Monty unavailable"):
        replay(python_plan(), bars())


def test_signal_signature_rejects_annotations():
    python = python_plan()
    python.code = python.code.replace("signal(closes):", "signal(closes) -> bool:")
    with pytest.raises(InvalidSignal, match="annotations"):
        agent.verify(Reply(answer="test", plan=python))


def test_failed_forward_run_keeps_the_stored_ledger(monkeypatch):
    spec = plan(symbol="ETH").model_dump()
    stored = dict(
        activeSince="2025-04-29T12:00:00+00:00",
        last="2025-04-28",
        lots=[dict(quantity="1", day="2025-04-28", age=0)],
        changes=[],
    )
    job = dict(spec=spec, result=stored)
    snapshot = repr(stored)
    monkeypatch.setattr(strategies.market_data, "history", lambda symbol: bars())

    def offline(symbol):
        raise MissingData()

    monkeypatch.setattr(signals, "quote", offline)
    with pytest.raises(MissingData):
        strategies.evaluate(job)
    # The worker saves job["result"] after a failure. It must not be half-updated.
    assert repr(job["result"]) == snapshot
    monkeypatch.setattr(signals, "quote", lambda symbol: ("100", "fixture"))
    result = strategies.evaluate(job)[0]
    assert result["changes"][0]["side"] == "sell"
    for _ in range(3):
        result = strategies.evaluate(job | dict(result=result))[0]
    # Marks within 15 minutes replace the live point instead of growing the curve.
    assert len(result["points"]) == 2
