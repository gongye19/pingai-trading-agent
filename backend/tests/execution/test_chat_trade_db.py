"""Chat approvals with SDK signing, isolated accounts and fake transport."""

from uuid import UUID, uuid4

import pytest

from app.conversation import approvals
from app.database import connect
from tests.support.models import call, returns
from tests.support.workspace import P, model, op, post, prepare


def test_chat_trade_filled_matches_account_and_survives_login(
    clients, signed_exchange, monkeypatch
):
    a, b = clients
    address, _, info, submitted = signed_exchange
    login = dict(username="receipt-test", password=uuid4().hex)
    post(a, "register", **login)
    receipt = dict(oid=801, avgPx="1999", totalSz="0.0099")
    info["replies"] = {
        "order": {
            "status": "ok",
            "response": {"data": {"statuses": [{"filled": receipt}]}},
        }
    }
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    seen = model(monkeypatch, order, "Check the trade receipt.")
    question = "Buy $20 of ETH on Testnet"
    reply = post(a, "chat", question=question, session_id="chat-eth")
    (card,) = reply["actions"]
    approval = reply["approval"]
    assert approval["id"] == card["id"] and card["state"] == "review"
    assert card["spec"]["symbol"] == "ETH" and card["spec"]["side"] == "buy"
    assert not submitted and not a.get(P + "account").json()["fills"]

    # Like the web client, persist a link on the turn, never a cached fill.
    turn = dict(
        question=question,
        answer=reply["answer"],
        model=reply["model"],
        tools=[dict(kind="trade", id=card["id"])],
        approval=approval,
    )
    chat = dict(id="chat-eth", title="ETH", scope=dict(entry="workspace"), turns=[turn])
    snap = dict(activeSession="chat-eth", sessions=[chat], trials=[])
    version = post(a, "sessions", version=0, **snap)["version"]
    decision = dict(run=approval["run"], approve=True)
    for choice in (True, False):
        other = b.post(
            P + "chat/approve", json=dict(run=approval["run"], approve=choice)
        )
        assert other.status_code == 404
    assert not submitted and op(a)["trades"][0]["state"] == "review"
    done = post(a, "chat/approve", **decision)
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    assert len(submitted) == 1
    (wire,) = submitted[0]["orders"]
    assert wire["c"] == "0x" + UUID(card["id"]).hex
    assert wire["t"] == {"limit": {"tif": "Ioc"}} and not wire["r"]
    assert wire["b"] and wire["s"] == receipt["totalSz"] == card["spec"]["quantity"]
    # Check the actual evidence passed to the model, not the scripted prose.
    tool = returns(seen)[-1]
    assert tool["status"] == "filled" and tool["result"] == receipt
    assert not done["actions"] and not done["approval"]
    (ref,) = done["evidence"]
    assert ref["id"] == card["id"] and ref["state"] == "filled"
    assert "0.0099 @ 1999" in ref["title"]
    turn["approval"]["decided"] = "approved"
    chat["turns"].append(
        dict(
            question="Approved in review",
            answer=done["answer"],
            model=done["model"],
            decision="approved",
        )
    )
    post(a, "sessions", version=version, **snap)

    report_exchange_fill(info)
    assert_account_receipt(a, address, receipt)
    assert not b.get(P + "sessions").json().get("sessions")
    assert not op(b)["trades"] and not op(b)["events"]
    assert b.get(P + "account").status_code == 409
    post(a, "logout")
    assert a.get(P + "operations").status_code == 401
    post(a, "identity")  # The browser bootstraps a new guest on reload after logout.
    assert not op(a)["trades"]
    post(a, "login", **login)
    sessions = a.get(P + "sessions").json()
    assert sessions["activeSession"] == chat["id"]
    (restored,) = sessions["sessions"]
    assert restored == chat
    snapshot = op(a)
    (trade,) = snapshot["trades"]
    assert trade["id"] == restored["turns"][0]["tools"][0]["id"]
    assert trade["state"] == "filled" and trade["result"] == receipt
    events = [e["title"] for e in snapshot["events"] if e["ref"] == trade["id"]]
    assert events == ["Testnet · filled", "Testnet · confirmed", "Testnet · review"]
    assert_account_receipt(a, address, trade["result"])

    seen = model(monkeypatch, call("workspace_records"), "See the receipt.")
    followup = post(a, "chat", session_id=chat["id"], question="刚才那笔成交了吗？")
    assert followup["evidence"] == [ref]
    (record,) = returns(seen)[-1]["trades"]
    assert str(record["id"]) == trade["id"] and record["result"] == receipt
    assert record["state"] == "filled" and len(submitted) == 1


def report_exchange_fill(info):
    # The account endpoint reads the exchange independently of the app ledger.
    info["historicalOrders"] = [
        dict(status="filled", order=dict(coin="ETH", oid=801, sz="0", origSz="0.0099"))
    ]
    info["userFills"] = [
        dict(
            coin="ETH",
            tid=73,
            oid=801,
            sz="0.0099",
            px="1999",
            dir="Open Long",
            time=1750000000000,
            fee="0.01",
            closedPnl="0",
        )
    ]
    info["clearinghouseState"]["assetPositions"] = [
        {"position": dict(coin="ETH", szi="0.0099", entryPx="1999")}
    ]


def assert_account_receipt(client, address, receipt):
    account = client.get(P + "account").json()
    assert account["network"] == "testnet" and account["address"] == address
    (history,) = account["history"]
    (fill,) = account["fills"]
    (position,) = account["positions"]
    assert history["status"] == "filled"
    assert history["order"]["oid"] == fill["oid"] == receipt["oid"]
    assert history["order"]["coin"] == fill["coin"] == position["coin"] == "ETH"
    assert fill["px"] == receipt["avgPx"] == position["entryPx"]
    assert fill["sz"] == receipt["totalSz"] == position["szi"]


@pytest.mark.parametrize(
    ("outcome", "state", "receipt"),
    [
        ({"resting": {"oid": 712}}, "resting", {"oid": 712}),
        ({"error": "Order refused"}, "rejected", {"reason": "Order refused"}),
    ],
)
def test_chat_trade_without_fill(
    clients, signed_exchange, monkeypatch, outcome, state, receipt
):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    info["replies"] = {
        "order": {"status": "ok", "response": {"data": {"statuses": [outcome]}}}
    }
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20, limit=1900)
    seen = model(monkeypatch, order, "Review the order status.")
    reply = post(a, "chat", session_id="gtc", question="Buy $20 ETH at $1900")
    post(a, "chat/approve", run=reply["approval"]["run"], approve=True)
    result = returns(seen)[-1]
    snapshot = op(a)
    (trade,) = snapshot["trades"]
    assert result["status"] == trade["state"] == state
    assert result["result"] == trade["result"] == receipt
    assert len(submitted) == 1 and not a.get(P + "account").json()["fills"]
    assert all("filled" not in event["title"] for event in snapshot["events"])


def test_chat_timeout_reconciles_without_resubmitting(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20, limit=2000)
    seen = model(monkeypatch, order, "Awaiting reconciliation.")
    reply = post(a, "chat", session_id="slow", question="Buy $20 ETH at $2000")
    decision = dict(run=reply["approval"]["run"], approve=True)
    post(a, "chat/approve", **decision)  # The fake SDK transport raises TimeoutError.
    (trade,) = op(a)["trades"]
    assert trade["state"] == returns(seen)[-1]["status"] == "unknown"
    assert not trade["result"] and len(submitted) == 1
    assert a.post(P + "chat/approve", json=decision).status_code == 409

    info["orderStatus"] = dict(
        status="order", order=dict(status="filled", order=dict(oid=812, sz="0"))
    )
    query = dict(id=reply["approval"]["id"], operation="reconcile")
    # The status feed can be ahead of the fills feed.
    assert post(a, "trade", **query)["state"] == "unknown"
    fill = dict(coin="ETH", oid=812, tid=29, sz="0.01", px="1999")
    info["userFills"] = [fill, fill]
    for _ in range(2):
        final = post(a, "trade", **query)
        assert final["state"] == "filled" and final["result"]["fills"] == [fill]
        assert final["result"]["totalSz"] == "0.01"
    snapshot = op(a)
    assert snapshot["trades"] == [final] and len(submitted) == 1
    assert [e["title"] for e in snapshot["events"]].count("Testnet · filled") == 1


def test_expired_chat_decision_never_submits(clients, signed_exchange, monkeypatch):
    a, _ = clients
    _, _, _, submitted = signed_exchange
    monkeypatch.setattr(approvals, "MINUTES", 0)
    model(monkeypatch, prepare(kind="order", symbol="ETH", side="buy", usd=20))
    reply = post(a, "chat", session_id="late", question="Buy $20 ETH")
    for choice in (True, False):
        body = dict(run=reply["approval"]["run"], approve=choice)
        response = a.post(P + "chat/approve", json=body)
        assert response.status_code == 409 and "expired" in response.json()["detail"]
    assert not submitted and not a.get(P + "account").json()["fills"]


@pytest.mark.parametrize(
    "created, expires",
    [
        # MINUTES=0 gives created == expires; a clock step back made this claimable.
        ("3 seconds", "3 seconds"),
        ("3 seconds", "10 minutes"),
    ],
)
def test_decision_outside_created_to_expires_never_submits(
    clients, signed_exchange, monkeypatch, created, expires
):
    a, _ = clients
    _, _, _, submitted = signed_exchange
    model(monkeypatch, prepare(kind="order", symbol="ETH", side="buy", usd=20))
    reply = post(a, "chat", session_id="clock", question="Buy $20 ETH")
    run = reply["approval"]["run"]
    with connect() as db:
        db.execute(
            """UPDATE agent_runs SET created = now() + %s::interval,
            expires = now() + %s::interval WHERE id=%s""",
            (created, expires, run),
        )
    for choice in (True, False):
        response = a.post(P + "chat/approve", json=dict(run=run, approve=choice))
        assert response.status_code == 409 and "expired" in response.json()["detail"]
    with connect() as db:
        row = db.execute("SELECT state FROM agent_runs WHERE id=%s", (run,)).fetchone()
    assert row["state"] == "waiting"
    assert not submitted and not a.get(P + "account").json()["fills"]
