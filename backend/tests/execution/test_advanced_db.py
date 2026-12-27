"""Offline PostgreSQL and SDK transport. No external account or exchange."""

import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app.database import connect
from app.execution import advanced_queue as queue
from app.execution import testnet
from tests.support.workspace import P, op, post

BASE = "advanced/"
LEG = dict(symbol="ETH", side="buy", usd=20, reduce=False)
ICE = dict(kind="iceberg", count=3, intervalSeconds=10, limit=2000)
LEADER = "0x" + "2" * 40


def body(address, **kw):
    return dict(address=address, agentId=None, durationMinutes=30, legs=[LEG]) | kw


def preview(a, address, **kwargs):
    return post(a, BASE + "preview", **body(address, **kwargs))


def plan(a):
    return a.get(P + BASE + "list").json()["items"][0]


def decide(item):
    return dict(id=item["id"], revision=item["revision"])


def start(a, address, **kwargs):
    return post(a, BASE + "confirm", **decide(preview(a, address, **kwargs)))


def due():
    with connect() as db:
        db.execute("UPDATE advanced_orders SET due=now()-interval '1 second'")


@pytest.fixture
def venue(signed_exchange):
    address, cfg, data, sent = signed_exchange
    data["allMids"]["BTC"] = "60000"
    return address, cfg, data, sent


def fill(data, size="0.01"):
    receipt = {"filled": dict(oid=1, totalSz=size, avgPx="2000")}
    data["replies"] = {
        "order": {"status": "ok", "response": {"data": {"statuses": [receipt]}}}
    }


def test_bounded_iceberg_requires_owner_and_fills_one_slice_at_a_time(clients, venue):
    a, b = clients
    address, _, data, sent = venue
    first = preview(a, address, **ICE)
    assert first["state"] == "review" and first["budgetUsd"] == "60.00"
    assert first["agentId"] is None and first["spec"]["limit"] == 2000
    assert preview(a, address, **ICE)["id"] == first["id"]
    assert b.get(P + BASE + "list").json() == {"items": []}
    assert not queue.once() and not sent
    for action in ["confirm", "cancel"]:
        assert b.post(P + BASE + action, json=decide(first)).status_code == 404
    active = post(a, BASE + "confirm", **decide(first))
    assert active["state"] == "active"
    assert a.post(P + BASE + "confirm", json=decide(first)).status_code == 409
    data["allMids"]["ETH"] = "2100"
    assert queue.once() and not sent
    data["allMids"]["ETH"] = "2000"
    fill(data)
    for i in range(3):
        due()
        with ThreadPoolExecutor(max_workers=3) as pool:
            assert sum(pool.map(lambda _: queue.once(), range(3))) == 1
        assert len(sent) == i + 1 and not queue.once()
        assert sent[-1]["orders"][0]["p"] == "2000"
        assert sent[-1]["orders"][0]["t"] == {"limit": {"tif": "Ioc"}}
    result = plan(a)
    assert result["state"] == "completed" and result["completed"] == 3
    assert len(set(result["tradeIds"])) == 3 and len(op(a)["trades"]) == 3


@pytest.mark.parametrize(
    "why", ["key", "address", "agent", "expired", "cancel", "withdraw", "role"]
)
def test_authority_is_rechecked_each_time(clients, venue, why):
    a, _ = clients
    address, cfg, data, sent = venue
    row = start(a, address, **ICE)
    if why == "key":
        from eth_account import Account

        cfg["agentKey"] = Account.create().key
    elif why == "address":
        post(a, "wallet", address=None)
        post(a, "wallet", address=address)
    elif why == "agent":
        cfg["managed"] = uuid4()
    elif why == "expired":
        with connect() as db:
            db.execute("UPDATE advanced_orders SET expires=now()")
    elif why == "cancel":
        post(a, BASE + "cancel", **decide(row))
    elif why == "withdraw":
        cfg.clear()
    else:
        data["userRole"] = {"role": "missing"}
    queue.once()
    assert not sent and plan(a)["state"] in ("stopped", "expired", "cancelled")


@pytest.mark.parametrize("outcome", ["partial", "unknown", "rejected"])
def test_multi_leg_stops_after_uncertain_or_incomplete_fills(clients, venue, outcome):
    a, _ = clients
    address, _, data, sent = venue
    start(a, address, kind="multi_leg", legs=[LEG, LEG | {"symbol": "BTC"}])
    if outcome == "partial":
        fill(data, "0.001")
    if outcome == "rejected":
        data["replies"] = {"order": {"status": "err", "response": "no"}}
    assert queue.once()
    assert plan(a)["state"] == "stopped" and outcome in plan(a)["reason"]
    due()
    assert not queue.once() and len(sent) == 1
    trade = op(a)["trades"][0]
    assert trade["state"] == outcome
    post(a, "trade", id=trade["id"], operation="confirm")
    assert len(sent) == 1


def test_conditions_must_match_the_same_poll(clients, venue):
    a, _ = clients
    address, _, data, sent = venue
    checks = [
        dict(symbol="ETH", direction="above", price=2000),
        dict(symbol="BTC", direction="below", price=59000),
    ]
    start(a, address, kind="conditional", conditions=checks)
    for eth, btc in [("2000", "60000"), ("1900", "58000")]:
        data["allMids"].update(ETH=eth, BTC=btc)
        due()
        assert queue.once() and not sent
    data["allMids"]["ETH"] = "2000"
    due()
    assert queue.once() and len(sent) == 1


def test_trailing_tracks_high_water_and_forces_reduce_only(clients, venue):
    a, _ = clients
    address, _, data, sent = venue
    data["clearinghouseState"]["assetPositions"] = [
        {"position": {"coin": "ETH", "szi": "1"}}
    ]
    leg = LEG | dict(side="sell", reduce=True)
    active = start(a, address, kind="trailing", trailPct=5, legs=[leg])
    assert active["anchor"] == "2000"
    data["allMids"]["ETH"] = "2200"
    assert queue.once() and not sent and plan(a)["anchor"] == "2200"
    data["allMids"]["ETH"] = "2080"
    due()
    assert queue.once() and sent[0]["orders"][0]["r"]


def test_copy_excludes_old_opposite_and_repeated_leader_fills(clients, venue):
    a, _ = clients
    address, _, data, sent = venue
    start(a, address, kind="copy", leader=LEADER, count=2)
    fill(data, "0.0099")
    with connect() as db:
        db.execute("UPDATE advanced_orders SET started=now()-interval '5 seconds'")
    now = int(time.time() * 1000) - 10
    entry = dict(time=now, oid=9, coin="ETH", dir="Open Long", side="B", sz="10")
    rows = data["userFillsByTime"] = [
        entry | dict(time=now - 60000),
        entry | dict(oid=8, dir="Close Short"),
        entry | dict(oid=2, coin="BTC"),
    ]
    assert queue.once() and not sent
    rows.append(entry)
    due()
    assert queue.once() and len(sent) == 1 and plan(a)["completed"] == 1
    rows.append(entry | dict(time=now + 1))
    due()
    assert queue.once() and len(sent) == 1
    rows.append(entry | dict(oid=10))
    due()
    assert queue.once() and len(sent) == 2 and plan(a)["state"] == "completed"


def test_crash_after_claim_cannot_replay_a_leg(clients, venue, monkeypatch):
    a, _ = clients
    address, _, _, sent = venue
    start(a, address, **ICE)

    def crash(row):
        raise SystemExit

    monkeypatch.setattr(testnet, "submit", crash)
    with pytest.raises(SystemExit):
        queue.once()
    assert plan(a)["state"] == "executing"
    due()
    assert not queue.once() and not sent
    assert plan(a)["state"] == "stopped" and len(op(a)["trades"]) == 1


def test_preview_is_read_only_and_cannot_bypass_bounds(clients, exchange):
    a, _ = clients
    address, _, _, sent = exchange
    post(a, "wallet", address=address)
    review = preview(a, address, **ICE)
    assert a.post(P + BASE + "confirm", json=decide(review)).status_code == 403
    for bad in [
        dict(count=11),
        dict(legs=[LEG | {"usd": 101}]),
        dict(limit=None),
        dict(intervalSeconds=1),
        dict(network="mainnet"),
        dict(durationMinutes=1500),
        dict(kind="copy", leader=address),
        dict(kind="trailing", trailPct=5),
    ]:
        assert (
            a.post(P + BASE + "preview", json=body(address, **(ICE | bad))).status_code
            == 422
        )
    assert not sent and not queue.once()


def test_duplicate_senders_share_a_committed_attempt(clients, venue):
    a, _ = clients
    address, _, data, sent = venue
    fill(data)
    active = start(a, address, **ICE)
    row = queue.claim()
    spec = queue.advanced.Spec.model_validate(active["spec"])
    child = queue.reserve(row, spec)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: queue.submit(row, spec, child), range(3)))
    assert len(sent) == 1 and plan(a)["completed"] == 1
    assert len([e for e in op(a)["notifications"] if e["ref"] == str(child["id"])]) == 1


def test_preapproval_checks_revocation_and_manual_cap(clients, venue):
    a, _ = clients
    address, cfg, data, sent = venue
    card = preview(a, address, **ICE)
    cfg["maxOrderUsd"] = 15
    assert a.post(P + BASE + "confirm", json=decide(card)).status_code == 409
    cfg["maxOrderUsd"] = 100
    data["userRole"] = {"role": "missing"}
    assert a.post(P + BASE + "confirm", json=decide(card)).status_code == 403
    assert not sent and plan(a)["state"] == "review"


def test_deep_sell_limit_does_not_oversize_a_short(clients, venue):
    a, _ = clients
    address, _, _, sent = venue
    start(a, address, **(ICE | dict(limit=1, legs=[LEG | dict(side="sell")])))
    assert queue.once()
    assert plan(a)["state"] == "stopped" and not sent
