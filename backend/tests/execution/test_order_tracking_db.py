"""Exchange status, acknowledgement and fills can arrive independently."""

import pytest

from app import database
from app.execution import orders
from tests.support.workspace import op, post


def execute(a, **fields):
    card = post(a, "prepare", **fields)
    return post(a, "trade", operation="confirm", id=card["id"])


def poll(a, age="40 seconds"):
    with database.connect() as db:
        db.execute("UPDATE trade_requests SET updated=now()-%s::interval", (age,))
    orders.due_reconciliation()
    return op(a)["trades"][0]


def test_late_split_fills_after_timeout(clients, signed_exchange):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    trade = execute(a, kind="order", symbol="ETH", side="buy", usd=20, limit=2000)
    assert trade["state"] == "unknown"
    info["orderStatus"] = dict(
        status="order",
        order=dict(status="filled", order=dict(oid=90, origSz="0.01", sz="0")),
    )
    fill = dict(tid=4, oid=90, sz="0.004", px="1999")
    info["userFills"] = [fill, fill]
    assert poll(a, "6 seconds")["state"] == "partial"
    info["userFills"] = [dict(tid=5, oid=90, sz="0.006", px="1998")]
    final = poll(a)
    assert final["state"] == "filled"
    assert final["result"]["avgPx"] == "1998.4"
    assert len(submitted) == 1


def test_old_resting_order_and_cancel_race(clients, signed_exchange):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    execute(a, kind="order", symbol="ETH", side="buy", usd=20, limit=2000)
    with database.connect() as db:
        db.execute(
            "UPDATE trade_requests SET created=now()-interval '2 days',state='resting'"
        )
    info["orderStatus"] = dict(
        status="order",
        order=dict(status="canceled", order=dict(oid=90, origSz="0.01", sz="0.006")),
    )
    assert poll(a, "10 minutes")["state"] == "unknown"
    info["userFills"] = [dict(tid=5, oid=90, sz="0.004", px="1998")]
    final = poll(a, "10 minutes")
    assert final["state"] == "cancelled"
    assert final["result"]["totalSz"] == "0.004"
    assert len(submitted) == 1


@pytest.mark.parametrize("change", ["size", "cap", "balance"])
def test_modify_rechecks_limits_and_original_size(clients, signed_exchange, change):
    a, _ = clients
    _, cfg, info, submitted = signed_exchange
    card = post(a, "prepare", kind="modify", oid="123", limit=1950, usd=20)
    if change == "size":
        info["openOrders"][0]["sz"] = "0.003"
    if change == "cap":
        cfg["maxOrderUsd"] = 15
    if change == "balance":
        info["clearinghouseState"]["withdrawable"] = "1"
    assert post(a, "trade", operation="confirm", id=card["id"])["state"] == "rejected"
    assert not submitted


def test_cancel_acknowledgement_does_not_invent_success(clients, signed_exchange):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    info["replies"] = {"cancel": {"status": "ok", "response": {}}}
    assert execute(a, kind="cancel_all")["state"] == "unknown"
    info["openOrders"] = []
    info["orderStatus"] = dict(
        status="order", order=dict(status="filled", order=dict(oid=123, sz="0"))
    )
    assert poll(a)["state"] == "unknown"
    info["historicalOrders"] = [info["orderStatus"]["order"]]
    assert poll(a)["state"] == "cancel_incomplete"
    assert len(submitted) == 1


def test_modify_checks_replacement_id_after_timeout(
    clients, signed_exchange, monkeypatch
):
    from uuid import UUID

    from app.market import hyperliquid

    a, _ = clients
    _, _, info, submitted = signed_exchange
    info["replies"] = {"batchModify": {"status": "ok", "response": {}}}
    trade = execute(a, kind="modify", oid="123", limit=2000, usd=20)
    assert trade["state"] == "unknown"
    cloid = "0x" + UUID(trade["id"]).hex
    assert submitted[0]["modifies"][0]["order"]["c"] == cloid
    queries = []

    def lookup(name, **params):
        if name == "orderStatus":
            queries.append(params["oid"])
            return dict(
                status="order",
                order=dict(status="open", order=dict(oid=124, sz="0.01")),
            )
        return info[name]

    monkeypatch.setattr(hyperliquid, "info", lookup)
    assert poll(a)["result"]["oid"] == 124
    assert queries == [cloid] and len(submitted) == 1


def test_immediate_partial_and_repeated_checks(clients, signed_exchange):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    info["replies"] = {
        "order": dict(
            status="ok",
            response=dict(
                data=dict(
                    statuses=[dict(filled=dict(oid=122, avgPx="1990", totalSz="0.004"))]
                )
            ),
        )
    }
    trade = execute(a, kind="order", symbol="ETH", side="buy", usd=20)
    assert trade["state"] == "partial"
    info["orderStatus"] = dict(
        status="order", order=dict(status="canceled", order=dict(oid=122, sz="0.0059"))
    )
    info["userFills"] = [dict(tid=3, oid=122, sz="0.004", px="1990")]
    final = poll(a)
    assert final["state"] == "cancelled" and final["result"]["totalSz"] == "0.004"
    assert len(submitted) == 1


def test_impossible_immediate_fill_never_credits_inventory(clients, signed_exchange):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    info["replies"] = {
        "order": dict(
            status="ok",
            response=dict(
                data=dict(
                    statuses=[dict(filled=dict(oid=12, avgPx="2000", totalSz="0.0125"))]
                )
            ),
        )
    }
    trade = execute(a, kind="order", symbol="ETH", side="buy", usd=25)
    assert submitted[0]["orders"][0]["s"] == "0.0124"
    assert trade["state"] == "unknown" and not trade["result"]
    assert len(submitted) == 1


def test_history_and_status_use_read_only_transport(clients, signed_exchange):
    from uuid import UUID

    from app.conversation import tools

    a, _ = clients
    _, _, info, submitted = signed_exchange
    owner = UUID(post(a, "identity")["id"])
    info["orderStatus"] = {"status": "unknownOid"}
    assert tools.order_status(owner, 123)["data"] == info["orderStatus"]
    assert tools.testnet_history(owner, "orders")["data"] == []
    assert not submitted


def test_preflight_timeout_is_not_an_ambiguous_submission(
    clients, signed_exchange, monkeypatch
):
    from app.market import hyperliquid

    a, _ = clients
    _, _, _, submitted = signed_exchange
    trade = post(a, "prepare", kind="order", symbol="ETH", side="buy", usd=20)

    def unavailable(*args, **kw):
        raise TimeoutError("private upstream message")

    monkeypatch.setattr(hyperliquid, "info", unavailable)
    result = post(a, "trade", operation="confirm", id=trade["id"])
    assert result["state"] == "rejected"
    assert "not sent" in result["result"]["reason"]
    assert "private" not in result["result"]["reason"]
    assert not submitted


def test_detail_enrichment_does_not_report_two_fills(clients, signed_exchange):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    info["replies"] = {
        "order": dict(
            status="ok",
            response=dict(
                data=dict(
                    statuses=[dict(filled=dict(oid=12, avgPx="2000", totalSz="0.01"))]
                )
            ),
        )
    }
    trade = execute(a, kind="order", symbol="ETH", side="buy", usd=20, limit=2000)
    assert trade["state"] == "filled"
    info["orderStatus"] = dict(
        status="order", order=dict(status="filled", order=dict(oid=12, sz="0"))
    )
    info["userFills"] = [dict(tid=3, oid=12, sz="0.01", px="2000")]
    assert poll(a, "6 seconds")["result"]["fills"] == info["userFills"]
    assert [e["title"] for e in op(a)["events"]].count("Testnet · filled") == 1
    assert len(submitted) == 1
