"""A completed experiment becomes a durable strategy through /prepare and /command,
as the workspace does it: one card per experiment, the reviewed revision only, and
Testnet orders only with signing. Simulation stays labelled and order-free."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from eth_account import Account

from app import database, worker
from app.automation import strategies, work
from tests.support.models import python_plan
from tests.support.workspace import P, force_due, model, op, post, prepare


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
    receipt = dict(oid=7, avgPx="2000", totalSz="0.0124")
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
    assert submitted[0]["orders"][0]["s"] == receipt["totalSz"]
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


def test_legacy_or_unbound_testnet_strategies_never_send_automatically(
    clients, exchange, monkeypatch
):
    a, _ = clients
    address, cfg, info, submitted = exchange
    info["replies"] = {
        "order": {"status": "ok", "response": {"data": {"statuses": ["success"]}}}
    }
    uid = UUID(post(a, "identity")["id"])
    # Saved before the reviewed account was recorded.
    spec = python_plan().model_dump() | dict(
        symbol="ETH", amount=25, executionMode="testnet"
    )
    legacy = work.change(uid, work.add(uid, "strategy", spec, "s")["id"], "start")
    # Previewed while no account was bound: it observes only.
    unbound = post(a, "prepare", **experiment(a, "ETH"))
    assert unbound["spec"]["account"] is None
    unbound = command(a, unbound, "start").json()
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    signal(monkeypatch)
    run(2)
    rows = strategies_of(a)
    assert {rows[str(legacy["id"])]["state"], rows[unbound["id"]]["state"]} == {
        "active"
    }
    assert not op(a)["trades"] and not submitted
    # A fresh review with the bound account is what lets a strategy trade.
    draft = post(a, "prepare", **experiment(a, "ETH"))
    assert draft["spec"]["account"] == address
    command(a, draft, "start").raise_for_status()
    run()
    (trade,) = op(a)["trades"]
    assert trade["strategy"] == draft["id"] and len(submitted) == 1


@pytest.mark.parametrize("usd", [9.99, 1000.01])
def test_testnet_amount_outside_order_range_is_refused_in_board_and_chat(
    clients, exchange, monkeypatch, usd
):
    a, _ = clients
    address, cfg, _, submitted = exchange
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    action = experiment(a, "ETH") | dict(usd=usd, capital=5000)
    refused = a.post(P + "prepare", json=action)
    assert refused.status_code == 422
    assert "10" in refused.json()["detail"] and "1000" in refused.json()["detail"]
    model(monkeypatch, prepare(**action), "不能发布。")
    reply = post(a, "chat", question="发布这个策略", session_id="research")
    assert not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not submitted
    # Simulation places no orders, so any amount within its capital is fine.
    sim = post(a, "prepare", **(experiment(a, "XBI") | dict(usd=usd, capital=5000)))
    assert sim["spec"]["executionMode"] == "simulation" and "account" not in sim["spec"]


def test_rebinding_never_sends_from_the_new_account(clients, exchange, monkeypatch):
    a, _ = clients
    address, cfg, info, submitted = exchange
    info["replies"] = {
        "order": {"status": "ok", "response": {"data": {"statuses": ["success"]}}}
    }
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    card = post(a, "prepare", **experiment(a, "ETH"))
    command(a, card, "start").raise_for_status()
    signal(monkeypatch)
    run()
    (sent,) = op(a)["trades"]
    assert sent["address"] == address and len(submitted) == 1
    # A pending review prepared for the old account cannot be confirmed later.
    pending = post(a, "prepare", kind="order", symbol="ETH", side="buy", usd=20)
    other = "0x" + "2" * 40
    post(a, "wallet", address=other)
    info["userRole"]["data"]["user"] = other
    assert op(a)["signing"] is True
    confirm = dict(id=pending["id"], operation="confirm")
    assert a.post(P + "trade", json=confirm).status_code == 409
    run(2)
    assert len(submitted) == 1
    assert {t["address"] for t in op(a)["trades"]} == {address}
    # Resuming under the new account is refused until a fresh review.
    paused = command(a, strategies_of(a)[card["id"]], "pause").json()
    refused = command(a, paused, "resume")
    assert refused.status_code == 409 and "account" in refused.json()["detail"]


def test_rounded_below_minimum_shows_one_reason_per_signal(
    clients, exchange, monkeypatch
):
    a, b = clients
    address, cfg, _, submitted = exchange
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    # ETH mid 2000, buy guard 2010, 4 decimals: 10 USD rounds to 9.849 USD.
    card = post(a, "prepare", **(experiment(a, "ETH") | dict(usd=10)))
    sim = post(a, "prepare", **(experiment(a, "XBI") | dict(usd=10)))
    for draft in (card, sim):
        command(a, draft, "start").raise_for_status()
    signal(monkeypatch)
    run(3)

    def refusals(client):
        return [e for e in op(client)["events"] if "order not sent" in e["title"]]

    (shown,) = refusals(a)
    # The Activity list shows titles only, so the reason is in the title.
    assert shown["ref"] == card["id"] and shown["unread"]
    assert "9.85 USD" in shown["title"] and "10 USD Testnet minimum" in shown["title"]
    assert not submitted and not op(a)["trades"] and not refusals(b)
    assert strategies_of(a)[card["id"]]["spec"]["amount"] == 10  # Never resized.
    post(a, "read", id=shown["id"])
    run(2)
    assert refusals(a) == [shown | {"unread": False}]
    # A person reviewing the same signal sees the reason directly, not another alert.
    buy = dict(kind="order", side="buy", strategy=card["id"], symbol="ETH", usd=10)
    manual = a.post(P + "prepare", json=buy)
    assert manual.status_code == 422 and "10 USD" in manual.json()["detail"]
    assert len(refusals(a)) == 1 and not submitted


def test_one_refusal_event_per_signal_under_concurrent_runs(clients):
    a, _ = clients
    uid = UUID(post(a, "identity")["id"])
    key = uuid4()

    def write(signal):
        return work.event_once(uid, key, "strategy", "not sent", {}, signal)

    with ThreadPoolExecutor(4) as pool:
        first = list(pool.map(write, ["day-1"] * 4))
    assert sorted(first) == [False, False, False, True]
    assert write("day-2") and not write("day-1")
    with database.connect() as db:
        rows = db.execute(
            "SELECT detail FROM work_events WHERE owner=%s AND ref=%s", (uid, key)
        ).fetchall()
    assert sorted(r["detail"]["once"] for r in rows) == ["day-1", "day-2"]
