"""A change of venue coverage cannot upgrade a simulation to a Testnet order."""

from decimal import Decimal

import pytest

from app import worker
from app.errors import Unavailable
from app.execution import orders
from app.market import market_data, markets
from tests.support.models import bars, feed
from tests.support.proposals import API, proposal
from tests.support.workspace import wait_for_job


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
    wait_for_job(worker.once)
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
    from tests.support.workspace import model, post, prepare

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


@pytest.mark.parametrize("market", ["unlisted", "isolated-only"])
def test_explicit_testnet_is_refused_instead_of_simulated(
    clients, signed_exchange, market
):
    a, _ = clients
    symbol = "XBI" if market == "unlisted" else "ETH"
    if market == "isolated-only":
        eth = next(r for r in markets.directory() if r["coin"] == symbol)
        eth["isolatedOnly"] = True
    action = proposal(a, symbol)
    refused = a.post(API + "prepare", json=action | {"executionMode": "testnet"})
    assert refused.status_code == 422 and symbol in refused.json()["detail"]
    assert not a.get(API + "operations").json()["items"]
    # Leaving the mode out, or choosing simulation, still previews locally.
    for fields in ({}, {"executionMode": "simulation"}):
        card = a.post(API + "prepare", json=action | fields).json()
        assert card["state"] == "draft"
        assert card["spec"]["executionMode"] == "simulation"
    assert not signed_exchange[-1]
