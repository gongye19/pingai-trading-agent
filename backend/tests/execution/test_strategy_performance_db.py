"""Testnet attribution and timeline, using only local receipts."""

from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.automation import work
from app.database import connect
from tests.support.workspace import P, post

ADDRESS = "0x" + "a" * 40
OTHER = "0x" + "b" * 40
ENDPOINT = "strategy/performance"


def strategy(client, mode="testnet", state="active", address=ADDRESS):
    uid = UUID(post(client, "identity")["id"])
    spec = dict(symbol="ETH", account=address, executionMode=mode, hold=3)
    row = work.add(uid, "strategy", spec)
    with connect() as db:
        db.execute(
            "UPDATE work_items SET state=%s,result=%s WHERE id=%s",
            (
                state,
                Jsonb(dict(net="9999", points=[["now", 9999]], price="110")),
                row["id"],
            ),
        )
    return uid, str(row["id"])


def ticket(owner, key, side, receipt, state="filled", address=ADDRESS):
    with connect() as db:
        db.execute(
            """INSERT INTO trade_requests
                    (id,owner,address,strategy_id,draft,receipt,state,expires)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,now())""",
            (
                uuid4(),
                owner,
                address,
                key,
                Jsonb(dict(action="order", side=side, symbol="ETH")),
                Jsonb(receipt),
                state,
            ),
        )


def test_ledger_scopes_aggregates_and_partial_fills(clients):
    a, b = clients
    for c in clients:
        post(c, "wallet", address=ADDRESS)
    uid, key = strategy(a)
    other, _ = strategy(b)
    _, another = strategy(a)
    t = 1725550000000
    first = dict(oid=5, tid=77, time=t, sz="1", px="100")
    second = dict(oid=5, tid=78, time=t + 1, sz="2", px="103")
    buy = dict(oid=5, totalSz="3", avgPx="102", fills=[second, first, first])
    ticket(uid, key, "buy", buy, "partial")
    ticket(
        uid,
        key,
        "sell",
        dict(
            oid=6,
            totalSz="1",
            avgPx="110",
            fills=[dict(oid=6, tid=79, time=t + 2, sz="1", px="110")],
        ),
    )
    ticket(uid, key, "buy", buy, address=OTHER)
    ticket(uid, another, "buy", buy)
    ticket(uid, None, "buy", buy)
    ticket(other, key, "buy", buy)
    assert b.post(P + ENDPOINT, json=dict(id=key)).status_code == 404
    assert a.post(P + ENDPOINT, json=dict(id=key, address=OTHER)).status_code == 422
    data = post(a, ENDPOINT, id=key)
    assert data["complete"] and len(data["orders"]) == 2
    assert [f["time"] for f in data["fills"]] == [t, t + 1, t + 2]
    assert [(f["cash"], f["quantity"]) for f in data["fills"]] == [
        ("-100", "1"),
        ("-306", "3"),
        ("-196", "2"),
    ]
    post(a, "wallet", address=OTHER)
    assert a.post(P + ENDPOINT, json=dict(id=key)).status_code == 409


def test_empty_ineligible_and_summary_only(clients):
    a, _ = clients
    post(a, "wallet", address=ADDRESS)
    for options in (dict(mode="simulation"), dict(state="paused"), dict(address=None)):
        _, key = strategy(a, **options)
        assert a.post(P + ENDPOINT, json=dict(id=key)).status_code == 409
    uid, key = strategy(a)
    ticket(uid, key, "sell", {}, "rejected")
    data = post(a, ENDPOINT, id=key)
    assert data["fills"] == [] and data["complete"]
    items = a.get(P + "operations").json()["items"]
    assert next(i for i in items if i["id"] == key)["testnet"]["net"] is None
    ticket(uid, key, "sell", dict(oid=1, totalSz="2", avgPx="100"))
    data = post(a, ENDPOINT, id=key)
    assert data["fills"] == [] and not data["complete"] and len(data["orders"]) == 2
