"""Exercise the hosted research boundary with complete proxy configuration."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import database, worker
from app.automation import signals, strategies
from app.execution import orders, testnet
from app.main import app
from tests.api.test_public import HEADERS, configure
from tests.execution.test_review_authority_db import authorize as authorize
from tests.execution.test_review_authority_db import review
from tests.support.models import call, returns
from tests.support.proposals import proposal
from tests.support.workspace import P, command, force_due, model, op, post, wait_for_job

ADDRESS = "0x" + "1" * 40
ORDER = dict(kind="order", symbol="ETH", side="buy", usd=20)
ALERT = dict(kind="alert", symbol="ETH", direction="above", threshold=1900, lasts="24h")


def railway(monkeypatch, marker="RAILWAY_FUTURE_FLAG", value=""):
    configure(monkeypatch)
    monkeypatch.setenv(marker, value)


@pytest.mark.parametrize(
    "marker,value",
    [
        ("RAILWAY_PROJECT_ID", "demo"),
        ("RAILWAY_FUTURE_FLAG", ""),
        ("RAILWAY_REGION", "0"),
    ],
)
def test_any_marker_keeps_anonymous_research_only(clients, monkeypatch, marker, value):
    railway(monkeypatch, marker, value)
    monkeypatch.setattr(signals, "quote", lambda symbol: ("2011.53", "Fixture quote"))
    seen = model(monkeypatch, call("quote", symbol="ETH"), "报价 2011.53。")
    with (
        TestClient(app, base_url="https://api.internal", headers=HEADERS) as a,
        TestClient(app, base_url="https://api.internal", headers=HEADERS) as b,
    ):
        owner = post(a, "identity")
        assert not owner["username"] and post(b, "identity")["id"] != owner["id"]
        reply = post(a, "chat", question="ETH 现在报价是多少？", session_id="quote")
        assert returns(seen)[-1]["price"] == "2011.53"
        assert "Fixture quote" in reply["sources"] and not reply["approval"]
        alert = command(a, post(a, "prepare", **ALERT))
        wait_for_job(worker.once)
        state = op(a)
        (row,) = state["items"]
        assert row["id"] == alert["id"] and row["result"]["hit"]
        assert not op(b)["items"] and post(a, "identity")["id"] == owner["id"]
        assert state["researchOnly"] is True and not state["signing"]


@pytest.mark.parametrize(
    "path",
    [
        "register",
        "login",
        "wallet",
        "wallet/agent",
        "wallet/agent/prepare",
        "account",
        "account/controls",
        "advanced/list",
        "order",
        "tracking",
        "publish",
    ],
)
def test_hosted_guest_cannot_enable_trading(clients, monkeypatch, path):
    railway(monkeypatch)
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as web:
        owner = post(web, "identity")
        if path in ("register", "login"):
            res = web.post(
                P + path, json=dict(username="fixture", password=uuid4().hex)
            )
        elif path in ("wallet", "wallet/agent/prepare"):
            res = web.post(P + path, json=dict(address=ADDRESS))
        elif path in ("order", "tracking", "publish"):
            action = {
                "order": ORDER,
                "tracking": ALERT | dict(side="buy", usd=20),
                "publish": dict(
                    kind="publish",
                    target=str(uuid4()),
                    capital=1000,
                    usd=50,
                    executionMode="testnet",
                ),
            }[path]
            res = web.post(P + "prepare", json=action)
        else:
            res = web.get(P + path)
        assert res.status_code == 403
        assert post(web, "identity") == owner
        state = op(web)
        assert not state["address"] and not state["items"] and not state["trades"]


def test_local_workspace_still_supports_login_and_review(clients, signed_exchange):
    a, _ = clients
    credentials = dict(username="local-test", password=uuid4().hex)
    post(a, "register", **credentials)
    owner = post(a, "identity")
    card = review(a, "order")
    post(a, "logout")
    post(a, "identity")
    post(a, "login", **credentials)
    assert post(a, "identity") == owner
    state = op(a)
    assert not state.get("researchOnly") and state["signing"]
    assert state["address"] == signed_exchange[0]
    assert state["trades"][0]["id"] == card["id"] and not signed_exchange[-1]


@pytest.fixture
def prior(clients, authorize):
    # Same guest and database across the switch to Railway.
    a, _ = clients
    authorize()
    assert op(a)["signing"]
    return a


def test_existing_signed_order_hidden_and_unconfirmable(prior, exchange, monkeypatch):
    order = review(prior, "order")
    alert = review(prior, "alert")
    assert order["state"] == "review" and alert["state"] == "draft"
    prior.headers.update(HEADERS)
    railway(monkeypatch)
    res = prior.post(P + "trade", json=dict(id=order["id"], operation="confirm"))
    assert not exchange[-1] and res.status_code == 403
    res = prior.post(
        P + "command",
        json=dict(id=alert["id"], revision=alert["revision"], action="start"),
    )
    assert res.status_code == 403
    state = op(prior)
    assert not state["trades"] and not state["address"] and not state["signing"]
    assert not state.get("agentId") and not state["items"]
    assert order["id"] not in str(state) and alert["id"] not in str(state)


@pytest.mark.parametrize("kind", ["alert", "strategy"])
def test_old_automation_inert_while_pure_reminder_runs(
    prior, exchange, monkeypatch, kind
):
    action = (
        proposal(prior, "ETH") | dict(executionMode="testnet")
        if kind == "strategy"
        else ALERT | dict(side="buy", usd=20)
    )
    # Prepare via the public API so missing job origin cannot mask a bad claim.
    prior.headers.update(HEADERS)
    configure(monkeypatch)
    old = command(prior, post(prior, "prepare", **action))
    assert old["state"] == "active"
    force_due()
    railway(monkeypatch)
    reads = []

    def price(symbol):
        reads.append(symbol)
        return "2000", "Fixture quote"

    monkeypatch.setattr(signals, "quote", price)
    monkeypatch.setattr(
        strategies, "evaluate", lambda job: pytest.fail("old strategy ran")
    )
    reminder = command(prior, post(prior, "prepare", **(ALERT | dict(symbol="BTC"))))
    wait_for_job(worker.once)
    worker.once()
    assert reads == ["BTC"] and not exchange[-1]
    state = op(prior)
    assert old["id"] not in str(state) and not state["trades"]
    assert any(i["id"] == reminder["id"] and i["result"]["hit"] for i in state["items"])


def test_outstanding_order_does_not_reconcile_on_railway(prior, exchange, monkeypatch):
    draft = review(prior, "order")
    result = post(prior, "trade", id=draft["id"], operation="confirm")
    assert result["state"] == "unknown" and len(exchange[-1]) == 1
    with database.connect() as db:
        db.execute(
            "UPDATE trade_requests SET updated=now()-interval '1 hour' WHERE id=%s",
            (draft["id"],),
        )
    railway(monkeypatch)
    monkeypatch.setattr(testnet, "reconcile", lambda row: pytest.fail("reconciliation"))
    orders.due_reconciliation()
    assert len(exchange[-1]) == 1
