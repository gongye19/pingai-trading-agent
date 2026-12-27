"""A change of venue coverage cannot upgrade a simulation to a Testnet order."""

from decimal import Decimal
from uuid import UUID

import pytest
from test_research import bars, feed, python_plan

from app import database, market_data, markets, orders, work, worker
from app.errors import Unavailable

API = "/api/v1/"


def proposal(client, symbol):
    uid = UUID(client.post(API + "identity").json()["id"])
    spec = python_plan().model_dump() | dict(symbol=symbol)
    exp = work.add(uid, "experiment", spec, "research")
    with database.connect() as db:
        db.execute(
            """UPDATE work_items SET state='completed',
            result='{"result":{"fills":[{"day":1}]}}' WHERE id=%s""",
            (exp["id"],),
        )
    return dict(kind="publish", target=str(exp["id"]), capital=1000, usd=50)


def test_unlisted_symbol_never_upgrades_to_automatic_orders(clients, monkeypatch):
    a, b = clients
    action = proposal(a, "XBI")
    assert b.post(API + "prepare", json=action).status_code == 404
    card = a.post(API + "prepare", json=action).json()
    assert card["spec"]["executionMode"] == "simulation"
    assert a.post(API + "prepare", json=action).json()["id"] == card["id"]
    start = dict(id=card["id"], revision=card["revision"], action="start")
    assert a.post(API + "command", json=start).is_success
    assert a.post(API + "command", json=start).status_code == 409
    monkeypatch.setattr(market_data, "series", feed(bars))
    monkeypatch.setattr(markets, "venue", lambda _: pytest.fail("mode already fixed"))
    assert worker.once()
    data = a.get(API + "operations").json()
    (strategy,) = data["items"]
    assert strategy["spec"]["executionMode"] == "simulation"
    assert Decimal(strategy["result"]["net"]) == 0
    assert not data["trades"] and not strategy["testnet"]
    assert not orders.follow(strategy)
    assert b.get(API + "operations").json()["items"] == []


def test_changed_execution_mode_invalidates_old_review(clients, monkeypatch):
    a, _ = clients
    action = proposal(a, "ETH")
    rows = markets.directory()
    eth = next(r for r in rows if r["coin"] == "ETH")
    eth["isolatedOnly"] = True
    old = a.post(API + "prepare", json=action).json()
    assert old["spec"]["executionMode"] == "simulation"
    eth["isolatedOnly"] = False
    current = a.post(API + "prepare", json=action).json()
    assert current["spec"]["executionMode"] == "testnet"
    assert current["revision"] > old["revision"]
    stale = dict(id=old["id"], revision=old["revision"], action="start")
    assert a.post(API + "command", json=stale).status_code == 409

    def offline():
        raise Unavailable("Directory unavailable")

    monkeypatch.setattr(markets, "directory", offline)
    assert a.post(API + "prepare", json=action).status_code == 503
    assert (
        a.get(API + "operations").json()["items"][0]["revision"] == current["revision"]
    )


def test_replaced_strategy_requires_new_preview(clients, monkeypatch):
    from test_operations_db import model, post, prepare

    a, _ = clients
    action = proposal(a, "ETH")
    model(monkeypatch, prepare(**action), "ok")
    first = post(a, "chat", session_id="research", question="发布策略")
    card = first["actions"][0]
    post(a, "chat", session_id="research", question="等一下，先不发")
    old = dict(run=first["approval"]["run"], approve=True)
    assert a.post(API + "chat/approve", json=old).status_code == 409
    stale = dict(id=card["id"], revision=card["revision"], action="start")
    assert a.post(API + "command", json=stale).status_code == 409
    fresh = post(a, "prepare", **action)
    assert fresh["revision"] > card["revision"] and fresh["state"] == "draft"
