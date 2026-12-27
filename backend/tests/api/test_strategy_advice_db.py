"""Tool-free advice with a real GLM adapter behind a local HTTP fixture."""

import json
from uuid import uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app import database, public_access
from app.conversation import agent
from app.conversation.strategy_advisor import advisor
from app.main import app, group
from tests.api.test_public import HEADERS, configure
from tests.support.proposals import proposal
from tests.support.workspace import P, op

PATH = P + "strategy/advice"
READY = dict(answer="Request a preview.", status="ready")


@pytest.fixture
def model(monkeypatch):
    seen = []
    replies = []

    def respond(request):
        seen.append(json.loads(request.content))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"error": "private upstream message"})
        message = dict(role="assistant", content=json.dumps(reply))
        return httpx2.Response(
            200,
            json=dict(
                id="fixture",
                created=1,
                object="chat.completion",
                model="glm-5.4",
                choices=[dict(index=0, message=message, finish_reason="stop")],
            ),
        )

    config = ("glm-5.4", "fixture", "https://model.invalid")
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(respond))
    glm = agent.glm
    monkeypatch.setattr(agent, "config", lambda: config)
    monkeypatch.setattr(agent, "glm", lambda *args: glm(*args, http_client=http))
    advisor.cache_clear()
    try:
        yield replies, seen
    finally:
        advisor.cache_clear()


def form(web):
    return dict(
        target=proposal(web, "ETH")["target"],
        language="en",
        question="Check it",
        executionMode="simulation",
        capital=1200,
        usd=60,
        rulesConfirmed=True,
        durationConfirmed=True,
        reviewRequested=True,
    )


def test_frozen_rules_metrics_and_form_only_no_actions(clients, model):
    web, other = clients
    replies, seen = model
    body = form(web)
    proposal(other, "AVAX")
    result = dict(
        net=-12.5,
        drawdown=2.5,
        exits=1,
        open=0,
        skipped=0,
        fills=[{"private": "ledger"}],
        candles=[{"date": "2026-01-01"}, {"date": "2026-02-14"}],
    )
    with database.connect() as db:
        db.execute(
            "UPDATE work_items SET result=%s WHERE id=%s",
            (Jsonb(dict(result=result)), body["target"]),
        )
    before = op(web)
    opening = dict(target=body["target"], language="en", question="")
    clarify = dict(answer="Keep this rule?", status="clarify")
    retest = dict(answer="Backtest this change first.", status="retest")
    replies.extend([clarify, retest, READY])
    assert web.post(PATH, json=opening).json() == clarify | {
        "missing": ["rules", "duration", "executionMode", "capital", "usd"]
    }
    change = body | dict(
        question="Hold five sessions instead",
        reviewRequested=False,
        history=[dict(question="", answer=clarify["answer"])],
    )
    assert web.post(PATH, json=change).json() == retest | {"missing": []}
    assert web.post(PATH, json=body).json() == READY | {"missing": []}
    assert len(seen) == 3
    assert not any(req.get("tools") for req in seen)
    prompt = seen[-1]["messages"][-1]["content"]
    assert not any(x in prompt for x in ("ledger", "AVAX", body["target"]))
    context = json.loads(prompt)
    assert context["frozen"]["symbol"] == "ETH"
    assert context["frozen"]["hold"] == 2
    assert context["frozen"]["days"] == 45
    assert "checks" not in context["frozen"]
    assert context["frozen"]["amount"] == 100
    assert context["historical"] == dict(
        start="2026-01-01",
        end="2026-02-14",
        entries=1,
        netUSD=-12.5,
        returnPct="-1.2500",
        drawdownPct=2.5,
        exits=1,
        open=0,
        skipped=0,
    )
    assert context["form"]["usd"] == "60"
    assert op(web) == before


def test_no_model_can_override_incomplete_choices(clients, model):
    web, _ = clients
    replies, seen = model
    body = form(web)
    for changes, missing in [
        (dict(reviewRequested=False), []),
        (dict(question=""), []),
        (dict(rulesConfirmed=False, durationConfirmed=False), ["rules", "duration"]),
        (
            dict(executionMode=None, capital=None, usd=None),
            ["executionMode", "capital", "usd"],
        ),
        (dict(usd=1200.01), ["usd"]),
        (dict(executionMode="testnet", usd=9.99), ["usd"]),
        (dict(executionMode="testnet", usd=1000.01), ["usd"]),
    ]:
        replies.append(READY)
        reply = web.post(PATH, json=body | changes).json()
        assert reply["missing"] == missing
        assert reply["status"] == "clarify"
        assert reply["answer"] != READY["answer"]
    assert len(seen) == 7


def test_reject_before_model(clients, model, monkeypatch):
    web, other = clients
    _, seen = model
    body = form(web)
    assert other.post(PATH, json=body).status_code == 404
    for changes in [
        dict(rulesConfirmed="false"),
        dict(usd=2.011),
        dict(capital=0),
        dict(history=[dict(question="", answer="ok")] * 9),
        dict(question="x" * 1001),
        dict(kind="publish"),
        dict(hold=8),
    ]:
        assert web.post(PATH, json=body | changes).status_code == 422
    monkeypatch.setattr(agent, "config", lambda: ("test", "", ""))
    assert web.post(PATH, json=body).status_code == 503
    with database.connect() as db:
        db.execute("UPDATE work_items SET result='{}'")
    assert web.post(PATH, json=body).status_code == 409
    with database.connect() as db:
        db.execute("UPDATE work_items SET state='running'")
    assert web.post(PATH, json=body).status_code == 409
    assert not seen


def test_invalid_or_failed_model_cannot_retry_or_authorize(clients, model):
    web, _ = clients
    replies, seen = model
    body = form(web)
    for failure, code in [
        (READY | {"action": "publish"}, 502),
        (TimeoutError("private"), 504),
        (429, 429),
        (500, 502),
    ]:
        replies.append(failure)
        reply = web.post(PATH, json=body)
        assert reply.status_code == code, reply.text
        assert "private" not in reply.text
    assert len(seen) == 4


def test_shared_public_budget(clients, model, monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("PINGAI_USER_DAILY_REQUESTS", "1")
    assert group("strategy/advice", "POST") == "turn"
    replies, seen = model
    replies.append(READY)
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as web:
        token = public_access.source.set("fixture")
        try:
            body = form(web)
        finally:
            public_access.source.reset(token)
        foreign = body | dict(target=str(uuid4()))
        assert web.post(PATH, json=foreign).status_code == 404
        assert web.post(PATH, json=body).status_code == 200
        assert web.post(PATH, json=body).status_code == 429
    assert len(seen) == 1
