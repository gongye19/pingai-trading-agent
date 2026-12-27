"""Tracked orders with exact size and leverage: one approval, one attempt, and an
honest receipt when the leverage changed but the order did not follow."""

from uuid import UUID

import pytest
from hyperliquid.api import API
from psycopg.types.json import Jsonb

from app import database, worker
from app.automation import work
from app.errors import Problem
from app.execution import orders, testnet
from app.market import hyperliquid, markets
from tests.support.workspace import command, force_due, op, post, wait_for_job

COIN = "xyz:NVDA"
NOTE = "Leverage update acknowledged."


def filled(size):
    return {
        "status": "ok",
        "response": {
            "data": {"statuses": [{"filled": dict(oid=9, avgPx="205", totalSz=size)}]}
        },
    }


@pytest.fixture
def venue(signed_exchange, monkeypatch):
    """The exchange applies acknowledged leverage, so a later read can verify it."""
    address, cfg, info, sent = signed_exchange
    cfg["maxOrderUsd"] = 300
    rows = markets.directory()
    row = dict(rows[0], coin=COIN, base="NVDA", dex="xyz", szDecimals=3)
    row["isolatedOnly"] = True
    monkeypatch.setattr(markets, "directory", lambda: [*rows, row])
    info[("meta", "xyz")] = {"universe": [{"name": COIN, "szDecimals": 3}]}
    info["perpDexs"] = [None, {"name": "xyz"}]
    info["allMids"][COIN] = "195"
    info["orderStatus"] = {"status": "unknownOid"}
    info["activeAssetData"] = dict(
        user=address, coin=COIN, leverage=dict(type="cross", value=2)
    )
    info["replies"] = {
        "updateLeverage": {"status": "ok", "response": {"type": "default"}},
        "order": filled("1"),
    }
    after = []
    sdk = API.post

    def send(client, url_path, payload=None):
        result = sdk(client, url_path, payload)
        if url_path == "/exchange" and payload["action"]["type"] == "updateLeverage":
            info["activeAssetData"]["leverage"] = dict(type="isolated", value=5)
            for hook in after:
                hook()
        return result

    monkeypatch.setattr(API, "post", send)
    return info, sent, row, after


def terms(address, **fields):
    spec = dict(
        symbol=COIN,
        side="buy",
        threshold=200,
        direction="above",
        basis="price",
        interval=60,
        lasts="24h",
        quantity="1",
        leverage=5,
        cross=False,
        account=address,
    )
    return {k: v for k, v in (spec | fields).items() if v is not None}


def owner_of(client):
    return UUID(post(client, "identity")["id"])


def start(client, address, **fields):
    owner = owner_of(client)
    spec = terms(address, **fields)
    spec |= orders.tracking_review(owner, spec)
    draft = work.add(owner, "alert", spec)
    return command(client, dict(id=str(draft["id"]), revision=draft["revision"]))


def fire(info):
    info["allMids"][COIN] = "205"
    force_due()
    wait_for_job(worker.once)


def execution(client):
    (item,) = op(client)["items"]
    return item["execution"]


def poll():
    with database.connect() as db:
        db.execute("UPDATE trade_requests SET updated=now()-interval '1 hour'")
    orders.due_reconciliation()


def types(sent):
    return [x["type"] for x in sent]


def test_review_freezes_identity_and_sends_nothing(clients, signed_exchange, venue):
    a, b = clients
    address, *_ = signed_exchange
    _, sent, *_ = venue
    review = orders.tracking_review(owner_of(a), terms(address, symbol="XYZ:nvda"))
    assert review["symbol"] == COIN and review["szDecimals"] == 3
    assert UUID(review["bindingId"]) and "agentKey" not in review
    with pytest.raises(Problem):  # Another workspace never bound this address.
        orders.tracking_review(owner_of(b), terms(address))
    assert not sent


@pytest.mark.parametrize(
    "fields",
    [
        dict(quantity="0"),
        dict(quantity="-1"),
        dict(quantity="1e0"),
        dict(quantity="0.0001"),
        dict(quantity=1),
        dict(usd=50),
        dict(quantity=None),
        dict(leverage=None),
        dict(cross=None),
        dict(leverage=0),
        dict(leverage=11),
        dict(leverage=True),
        dict(cross=True),
        dict(quantity="2"),
        dict(side="sell", reduce=True),
    ],
)
def test_review_refuses_ambiguous_or_oversized_terms(
    clients, signed_exchange, venue, fields
):
    a, _ = clients
    with pytest.raises(Problem):
        orders.tracking_review(owner_of(a), terms(signed_exchange[0], **fields))
    assert not venue[1]


def test_matching_leverage_is_not_written_again(clients, signed_exchange, venue):
    a, _ = clients
    info, sent, *_ = venue
    info["activeAssetData"]["leverage"] = dict(type="isolated", value=5)
    start(a, signed_exchange[0])
    fire(info)
    assert types(sent) == ["order"]
    (trade,) = op(a)["trades"]
    assert trade["state"] == "filled"
    assert trade["result"]["leverageStatus"] == "unchanged"


@pytest.mark.parametrize(
    "change,reason",
    [
        ("open-order", "Existing open order conflicts"),
        ("precision", "precision changed"),
        ("balance", "Insufficient available balance"),
        ("rebound", "binding or instrument changed"),
    ],
)
def test_changed_account_or_market_stops_before_leverage(
    clients, signed_exchange, venue, change, reason
):
    a, _ = clients
    address, *_ = signed_exchange
    info, sent, row, _ = venue
    start(a, address)
    if change == "open-order":
        info["openOrders"] = [
            dict(coin=COIN, oid=5, sz="1", limitPx="150", side="B", reduceOnly=False)
        ]
    elif change == "precision":
        row["szDecimals"] = 2
    elif change == "balance":
        info["clearinghouseState"]["withdrawable"] = "1"
    else:  # A -> B -> A keeps the address but not the reviewed binding.
        for value in ("0x" + "2" * 40, address):
            post(a, "wallet", address=value)
    fire(info)
    assert not sent
    fresh = op(a)
    assert fresh["items"][0]["state"] == "completed" and fresh["notifications"]
    assert any(reason in e["title"] for e in fresh["events"])


@pytest.mark.parametrize("kind", ["twap", "submitting", "advanced"])
def test_unfinished_local_work_blocks_the_leverage_change(
    clients, signed_exchange, venue, kind
):
    a, _ = clients
    address, *_ = signed_exchange
    info, sent, *_ = venue
    start(a, address)
    owner = owner_of(a)
    with database.connect() as db:
        if kind == "advanced":
            db.execute(
                """INSERT INTO advanced_orders(owner,address,binding,spec,state,due)
                SELECT owner,address,binding_id,%s,'active',now()+interval '1 hour'
                FROM testnet_accounts WHERE owner=%s""",
                (Jsonb({"legs": [{"symbol": COIN}]}), owner),
            )
        else:
            db.execute(
                """INSERT INTO trade_requests(id,owner,address,draft,state,expires)
                VALUES(gen_random_uuid(),%s,%s,%s,%s,now()+interval '2 minutes')""",
                (
                    owner,
                    address,
                    Jsonb(dict(action="twap", symbol=COIN, minutes=30)),
                    "twap_active" if kind == "twap" else "submitting",
                ),
            )
    fire(info)
    assert not sent
    with database.connect() as db:
        row = db.execute(
            "SELECT * FROM trade_requests WHERE trigger_id LIKE 'alert:%'"
        ).fetchone()
    assert row["state"] == "rejected" and "Unfinished" in row["receipt"]["reason"]


def test_partial_fill_keeps_real_size_and_leverage(clients, signed_exchange, venue):
    a, _ = clients
    info, sent, *_ = venue
    start(a, signed_exchange[0])
    info["replies"]["order"] = filled("0.4")
    fire(info)
    (trade,) = op(a)["trades"]
    assert trade["state"] == "partial" and trade["result"]["totalSz"] == "0.4"
    assert trade["result"]["leverageStatus"] == "acknowledged"
    info["orderStatus"] = dict(
        status="order", order=dict(status="canceled", order=dict(oid=9, sz="0.6"))
    )
    info["userFills"] = [dict(tid=1, oid=9, sz="0.4", px="205", coin=COIN)]
    poll()
    (trade,) = op(a)["trades"]
    assert trade["state"] == "cancelled" and trade["result"]["totalSz"] == "0.4"
    assert trade["result"]["leverageStatus"] == "acknowledged"
    force_due()
    assert not worker.once()
    assert types(sent) == ["updateLeverage", "order"]


def test_rejected_order_reports_the_applied_leverage(clients, signed_exchange, venue):
    a, _ = clients
    info, sent, *_ = venue
    start(a, signed_exchange[0])
    info["replies"]["order"] = {"status": "err", "response": "fixture refusal"}
    fire(info)
    (trade,) = op(a)["trades"]
    assert trade["state"] == "rejected"
    assert trade["result"]["leverageStatus"] == "acknowledged"
    assert NOTE in trade["result"]["reason"]
    assert "fixture refusal" in trade["result"]["reason"]
    (receipt,) = orders.receipts(owner_of(a), None)
    assert receipt["receipt"]["leverageStatus"] == "acknowledged"
    assert receipt["order"]["leverage"] == 5 and receipt["order"]["cross"] is False
    poll()
    assert types(sent) == ["updateLeverage", "order"]


def test_order_timeout_polls_without_resending_or_new_events(
    clients, signed_exchange, venue
):
    a, _ = clients
    info, sent, *_ = venue
    start(a, signed_exchange[0])
    del info["replies"]["order"]  # The fake transport then times out.
    fire(info)
    first = op(a)
    assert first["trades"][0]["state"] == "unknown"
    assert first["trades"][0]["result"]["reason"].count(NOTE) == 1
    poll()
    poll()
    again = op(a)
    assert again["trades"][0]["result"] == first["trades"][0]["result"]
    assert len(again["events"]) == len(first["events"])
    info["orderStatus"] = dict(
        status="order", order=dict(status="filled", order=dict(oid=9, sz="0"))
    )
    info["userFills"] = [dict(tid=1, oid=9, sz="1", px="205", coin=COIN)]
    poll()
    (trade,) = op(a)["trades"]
    assert trade["state"] == "filled"
    assert trade["result"]["leverageStatus"] == "acknowledged"
    assert types(sent) == ["updateLeverage", "order"]


def test_pause_between_leverage_and_order_wins(clients, signed_exchange, venue):
    a, _ = clients
    info, sent, *_ = venue
    active = start(a, signed_exchange[0])
    submit = testnet.submit

    def paused(row, **kw):
        command(a, active, "pause")
        return submit(row, **kw)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(testnet, "submit", paused)
        fire(info)
    assert types(sent) == ["updateLeverage"]
    (trade,) = op(a)["trades"]
    assert trade["state"] == "rejected" and NOTE in trade["result"]["reason"]


def test_lost_leverage_reply_is_never_an_unknown_order(
    clients, signed_exchange, venue, monkeypatch
):
    a, _ = clients
    info, sent, _, after = venue
    start(a, signed_exchange[0])

    def lose():
        raise TimeoutError

    after.append(lose)
    fire(info)
    (trade,) = op(a)["trades"]
    assert trade["state"] == "unknown"
    assert trade["result"]["orderSent"] is False
    monkeypatch.setattr(
        hyperliquid, "info", lambda *a, **kw: pytest.fail("No order to look up")
    )
    poll()
    force_due()
    assert not worker.once()
    assert types(sent) == ["updateLeverage"]


def test_crash_before_checkpoint_recovers_without_an_order(
    clients, signed_exchange, venue
):
    a, _ = clients
    info, sent, _, after = venue
    start(a, signed_exchange[0])

    def crash():
        raise KeyboardInterrupt

    after.append(crash)
    with pytest.raises(KeyboardInterrupt):
        fire(info)
    assert op(a)["trades"][0]["state"] == "submitting"
    poll()
    (trade,) = op(a)["trades"]
    assert trade["state"] == "unknown" and trade["result"]["orderSent"] is False
    force_due()
    wait_for_job(worker.once)  # The retried task finds its trigger already used.
    assert types(sent) == ["updateLeverage"]
    assert op(a)["items"][0]["state"] == "completed"


def test_execution_shows_the_real_fill_after_many_newer_trades(
    clients, signed_exchange, venue
):
    a, b = clients
    address, *_ = signed_exchange
    info, *_ = venue
    active = start(a, address)
    assert execution(a) is None
    info["replies"]["order"] = filled("0.4")
    fire(info)
    owner = owner_of(a)
    with database.connect() as db:
        # Newer unrelated work must not push the linked order out of view, and a
        # forged link from another workspace must never be joined.
        db.execute(
            """INSERT INTO trade_requests(id,owner,address,draft,state,expires,created)
            SELECT gen_random_uuid(),%s,%s,'{"action":"order"}','rejected',now(),
                now()+interval '1 minute' FROM generate_series(1,60)""",
            (owner, address),
        )
        db.execute(
            """INSERT INTO trade_requests(id,owner,address,draft,state,expires,
                trigger_id,receipt,created)
            VALUES(gen_random_uuid(),%s,%s,'{"action":"order"}','filled',now(),%s,
                '{"totalSz":"99","oid":1}',now()+interval '1 minute')""",
            (owner_of(b), address, f"alert:{active['id']}"),
        )
        for _ in range(120):
            work.event(db, owner, UUID(active["id"]), "alert", "noise")
    done = execution(a)
    assert not any(t["id"] == done["id"] for t in op(a)["trades"])
    assert done["state"] == "partial"
    assert done["result"] == dict(totalSz="0.4", avgPx="205", oid=9)
    assert not op(b)["items"]


def test_execution_ignores_a_leverage_result_without_an_order(
    clients, signed_exchange, venue
):
    a, _ = clients
    info, sent, *_ = venue
    start(a, signed_exchange[0])
    info["replies"]["updateLeverage"] = {"status": "err", "response": "refused"}
    fire(info)
    (trade,) = op(a)["trades"]
    assert trade["state"] == "rejected" and trade["result"]["orderSent"] is False
    assert execution(a) is None and types(sent) == ["updateLeverage"]
    with database.connect() as db:  # Still at the leverage step.
        db.execute("UPDATE trade_requests SET state='submitting',receipt='{}'")
    assert execution(a) is None
    with database.connect() as db:  # Past it, waiting for the order reply.
        db.execute(
            """UPDATE trade_requests SET receipt='{"leverageStatus":"acknowledged"}'"""
        )
    assert execution(a) == dict(id=trade["id"], state="submitting", result={})


def test_execution_reports_an_unfilled_order_and_skips_plain_alerts(
    clients, signed_exchange, venue
):
    a, _ = clients
    info, *_ = venue
    start(a, signed_exchange[0])
    info["replies"]["order"] = {"status": "err", "response": "fixture refusal"}
    fire(info)
    done = execution(a)
    assert done["state"] == "rejected" and set(done["result"]) == {"reason"}
    plain = dict(kind="alert", symbol="ETH", direction="above", threshold=9000)
    post(a, "prepare", **plain)
    items = op(a)["items"]
    assert ["execution" in i for i in items] == [
        bool(i["spec"].get("side")) for i in items
    ]
