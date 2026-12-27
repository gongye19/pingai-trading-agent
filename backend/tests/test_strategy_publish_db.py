"""A completed experiment becomes a durable strategy through /prepare and /command,
as the workspace does it: one card per experiment, the reviewed revision only, and
Testnet orders only with signing. Simulation stays labelled and order-free."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from eth_account import Account
from test_operations_db import P, force_due, op, post
from test_research import python_plan

from app import database, strategies, work, worker


def experiment(client, symbol):
    """A completed backtest with fills, published as the workspace drags it."""
    uid = UUID(post(client, "identity")["id"])
    spec = python_plan().model_dump() | dict(symbol=symbol, amount=25)
    row = work.add(uid, "experiment", spec, "research")
    with database.connect() as db:
        db.execute(
            """UPDATE work_items SET state='completed',
            result='{"result":{"fills":[{"day":1}]}}' WHERE id=%s""",
            (row["id"],),
        )
    return dict(kind="publish", target=str(row["id"]), capital=100, usd=25)


def command(client, card, action):
    body = dict(id=card["id"], revision=card["revision"], action=action)
    return client.post(P + "command", json=body)


def signal(monkeypatch):
    """Every strategy run sees a funded entry for yesterday's close."""
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()

    def evaluate(job):
        fresh = dict(through=yesterday, last=yesterday, canEnter=True, price="2000")
        return job["result"] | fresh, job["spec"]["symbol"] + " · buy", {}

    monkeypatch.setattr(strategies, "evaluate", evaluate)


def run(times=1):
    for _ in range(times):
        force_due()
        while worker.once():
            pass


def strategies_of(client):
    return {x["id"]: x for x in op(client)["items"] if x["kind"] == "strategy"}


def test_publish_start_pause_resume_cancel_is_durable_and_isolated(
    clients, exchange, monkeypatch
):
    a, b = clients
    address, cfg, info, submitted = exchange
    receipt = dict(oid=7, avgPx="2000", totalSz="0.0125")
    info["replies"] = {
        "order": {
            "status": "ok",
            "response": {"data": {"statuses": [{"filled": receipt}]}},
        }
    }
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    eth, xbi = experiment(a, "ETH"), experiment(a, "XBI")

    card = post(a, "prepare", **eth)
    assert card["kind"] == "strategy" and card["state"] == "draft"
    assert (
        card["spec"]["executionMode"] == "testnet"
        and card["source_id"] == eth["target"]
    )
    assert post(a, "prepare", **eth)["id"] == card["id"]  # One card per experiment.
    assert b.post(P + "prepare", json=eth).status_code == 404
    assert command(b, card, "start").status_code == 404
    started = command(a, card, "start").json()
    assert started["state"] == "active" and command(a, card, "start").status_code == 409
    # The running version is frozen: a new amount cannot reach it.
    assert a.post(P + "prepare", json=eth | dict(usd=50)).status_code == 409
    sim = post(a, "prepare", **xbi)
    assert sim["spec"]["executionMode"] == "simulation"
    sim = command(a, sim, "start").json()

    signal(monkeypatch)
    run()
    data = op(a)
    assert data["address"] == address and data["signing"] is True
    (trade,) = data["trades"]
    assert trade["strategy"] == card["id"] and len(submitted) == 1
    rows = strategies_of(a)
    assert rows[card["id"]]["testnet"]["quantity"] == receipt["totalSz"]
    assert rows[sim["id"]]["testnet"] is None  # Simulation never trades.

    paused = command(a, started, "pause").json()
    assert paused["state"] == "paused"
    run(2)
    rows = strategies_of(a)
    assert (
        rows[card["id"]]["state"] == "paused" and rows[sim["id"]]["state"] == "active"
    )
    assert command(a, started, "resume").status_code == 409  # Old revision.
    resumed = command(a, paused, "resume").json()
    assert resumed["state"] == "active"
    cancelled = command(a, resumed, "cancel").json()
    assert cancelled["state"] == "cancelled"
    # Archived for good: no restart, no silent republish, still listed with its fills.
    assert command(a, cancelled, "start").status_code == 409
    assert a.post(P + "prepare", json=eth).status_code == 409
    rows = strategies_of(a)
    assert rows[card["id"]]["state"] == "cancelled"
    assert rows[card["id"]]["testnet"]["quantity"] == receipt["totalSz"]
    assert rows[sim["id"]]["state"] == "active" and len(submitted) == 1
    assert op(b)["items"] == [] and op(b)["trades"] == []


def test_revoked_authority_rejects_one_automatic_order_per_signal(
    clients, exchange, monkeypatch
):
    a, _ = clients
    address, cfg, info, submitted = exchange
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    card = post(a, "prepare", **experiment(a, "ETH"))
    command(a, card, "start").raise_for_status()
    info["userRole"] = {"role": "missing"}  # Revoked on the exchange.
    signal(monkeypatch)
    run(3)
    (trade,) = op(a)["trades"]
    assert trade["state"] == "rejected" and "revoked" in trade["result"]["reason"]
    assert not submitted
    # Authority restored: a person may review the same signal again, once.
    info["userRole"] = {"role": "agent", "data": {"user": address}}
    info["replies"] = {
        "order": {"status": "ok", "response": {"data": {"statuses": ["success"]}}}
    }
    buy = dict(kind="order", side="buy", strategy=card["id"], symbol="ETH", usd=25)
    review = post(a, "prepare", **buy)
    assert post(a, "trade", id=review["id"], operation="confirm")["state"] != "rejected"
    assert len(submitted) == 1 and len(op(a)["trades"]) == 2
