"""Local PostgreSQL, a simulated exchange transport, no external requests."""

import json
from uuid import UUID

import pytest
from eth_account import Account
from hyperliquid.api import API
from test_research import bars, call, feed, python_plan, scripted

from app import (
    agent,
    database,
    market_data,
    markets,
    orders,
    signals,
    strategies,
    testnet,
    work,
    worker,
)

P = "/api/v1/"


def post(client, path, **body):
    res = client.post(P + path, json=body)
    assert res.is_success, res.text
    return res.json()


def op(client):
    return client.get(P + "operations").json()


def command(client, item, action="start"):
    return post(
        client, "command", id=item["id"], revision=item["revision"], action=action
    )


def force_due():
    with database.connect() as db:
        db.execute(
            "UPDATE work_items SET due=now(),lease_until=now()-interval '1 second'"
        )


def model(monkeypatch, *steps):
    """The real agent and tools behind a scripted model: tool calls, then text."""
    fn, seen = scripted(*steps)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(fn))
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    return seen


def prepare(**action):
    return call("prepare_action", action=action)


def backtest():
    return call("propose_strategy", plan=python_plan().model_dump())


def test_confirm_leases_retries_alert_and_read_isolation(clients, monkeypatch):
    a, b = clients
    alert = prepare(kind="alert", symbol="ETH", threshold=100, direction="above")
    model(monkeypatch, alert, "Alert card ready")
    (draft,) = post(a, "chat", session_id="signal", question="ETH")["actions"]
    assert draft["state"] == "draft" and not work.claim()
    body = dict(action="start", revision=1, id=draft["id"])
    assert b.post(P + "command", json=body).status_code == 404
    current = command(a, draft)
    assert a.post(P + "command", json=body).status_code == 409
    lost = work.claim()
    assert lost and not work.claim()
    force_due()
    job = work.claim()
    assert not work.finish(lost, {}, "stale")
    assert work.finish(job, {}, error="timeout")
    assert not work.claim()
    prices = iter(("100", "107", "90", "110"))
    monkeypatch.setattr(signals, "quote", lambda s: (next(prices), "fixture"))
    for count in (1, 1, 1, 2):
        force_due()
        assert worker.once() and op(a)["unread"] == count
    assert not op(b)["items"] and not op(b)["unread"]
    post(b, "read")
    post(a, "read", id=op(a)["events"][0]["id"])
    assert op(a)["unread"] == 1
    post(a, "read")
    assert not op(a)["unread"]
    force_due()
    leased = work.claim()
    paused = command(a, current, "pause")
    assert not work.finish(leased, {}, "late") and not worker.once()
    assert command(a, paused, "resume")["state"] == "active"


def test_one_reply_runs_several_intents_independently(clients, monkeypatch):
    a, _ = clients
    monkeypatch.setattr(signals, "x_token", lambda owner: None)
    monkeypatch.setattr(signals, "quote", lambda s: ("91000", "fixture mid"))
    seen = model(
        monkeypatch,
        call("quote", symbol="BTC"),
        prepare(kind="alert", symbol="BTC", threshold=90000, direction="below"),
        prepare(kind="task", query="BTC ETF", source="X"),
        call("workspace_records"),
        "BTC is 91000 (fixture mid). Alert card ready; X is not authorized.",
    )
    reply = post(a, "chat", question="BTC alert, X news and my tasks", session_id="s")
    (card,) = reply["actions"]
    assert card["kind"] == "alert" and card["state"] == "draft"
    # The model keeps its own wording, and the host adds the review reminder.
    assert reply["answer"].startswith("BTC is 91000") and "Review" in reply["answer"]
    assert reply["sources"] == ["fixture mid", "PingAI workspace"]
    _, alert, refused, records = (
        p.content
        for m in seen[-1]
        for p in getattr(m, "parts", [])
        if p.part_kind == "tool-return"
    )
    assert alert["status"] == "card_ready_for_user"
    assert refused["error"] == "conflict" and "X" in refused["detail"]
    # The model sees this account's own records, including the new draft.
    assert [x["kind"] for x in records["items"]] == ["alert"]
    assert [x["kind"] for x in op(a)["items"]] == ["alert"]


def test_report_and_x_policy(clients, monkeypatch):
    a, _ = clients
    monkeypatch.setattr(signals, "x_token", lambda owner: None)
    task = dict(kind="task", query="NVDA", source="X", dailyAt="08:00")
    assert a.post(P + "prepare", json=task).status_code == 409
    task["source"] = "Hacker News"
    active = command(a, post(a, "prepare", **task))
    monkeypatch.setattr(
        signals,
        "headlines",
        lambda *args: [dict(title="news", url="https://example.org")],
    )
    for n in (1, 0):
        assert worker.once()
        report = op(a)["items"][0]
        assert report["result"]["newCount"] == n
        assert not work.claim()
        active = command(a, active, "run")
    assert op(a)["unread"] == 2
    rerun = dict(id=active["id"], revision=active["revision"], action="run")
    assert work.claim() and a.post(P + "command", json=rerun).status_code == 409
    force_due()  # The worker crashed and its lease expired.
    assert command(a, active, "run")["state"] == "active"


def test_monty_durable_experiment_publish_and_forward(clients, monkeypatch):
    a, b = clients
    model(monkeypatch, backtest(), "Backtest card ready")
    monkeypatch.setattr(market_data, "series", feed(bars))
    key = post(a, "chat", question="experiment", session_id="one")["id"]
    path = "runs/" + key
    publish = dict(kind="publish", target=key, capital=1500, usd=100)
    assert a.post(P + "prepare", json=publish).status_code == 409
    assert post(a, path)["status"] == "Running"
    assert b.get(P + path).status_code == 404
    assert worker.once()
    res = a.get(P + path).json()
    assert res["status"] == "Completed" and "bars" not in res and res["result"]["fills"]
    # The next turn's history is rebuilt on the server with the stored ledger figures.
    plan = python_plan().model_dump()
    turn = dict(
        question="experiment",
        answer="review",
        model="test",
        proposal=dict(id=key, plan=plan),
    )
    s = dict(id="one", title="t", scope=dict(entry="workspace"), turns=[turn])
    post(a, "sessions", version=0, sessions=[s], trials=[])
    seen = []

    async def capture(question, history, context, **kw):
        seen.append(history)
        return agent.Deps(question, answer="ok")

    real = agent.ask
    monkeypatch.setattr(agent, "ask", capture)
    post(a, "chat", question="上次回测买了几次", session_id="one")
    summary = json.loads(seen[-1][0][1])["summary"]
    assert (
        summary["buys"] == len(res["result"]["fills"])
        and summary["state"] == "completed"
    )
    post(b, "sessions", version=0, sessions=[s], trials=[])
    post(b, "chat", question="上次回测买了几次", session_id="one")
    # Another account cannot read this experiment through a copied proposal id.
    assert json.loads(seen[-1][0][1])["summary"] is None
    monkeypatch.setattr(agent, "ask", real)
    model(monkeypatch, backtest(), "Backtest card ready")
    assert b.post(P + "prepare", json=publish).status_code == 404
    old = post(a, "prepare", **publish)
    fresh = post(a, "prepare", **(publish | dict(capital=2000)))
    assert fresh["revision"] > old["revision"]
    stale = dict(id=old["id"], revision=old["revision"], action="start")
    assert a.post(P + "command", json=stale).status_code == 409
    command(a, fresh)
    assert a.post(P + "prepare", json=publish).status_code == 409
    assert worker.once()
    item = op(a)["items"][0]
    assert not item["result"]["changes"]
    item["result"]["activeSince"] = "2025-04-29T12:00:00+00:00"
    result, _, _ = strategies.evaluate(item)
    assert [c["side"] for c in result["changes"]][:2] == ["buy", "sell"]
    assert result["changes"][0]["price"] == "95"
    assert float(result["net"]) == pytest.approx(100 * 10 / 95)
    assert (
        strategies.evaluate(item | dict(result=result))[0]["changes"]
        == result["changes"]
    )
    key = post(a, "chat", question="another")["id"]
    post(a, "runs/" + key)
    job = work.claim()
    assert a.delete(P + "runs/" + key).json()["status"] == "Cancelled"
    assert not work.finish(job, {}, terminal="completed")


@pytest.fixture
def exchange(monkeypatch):
    address = "0x" + "1" * 40
    info = {
        "meta": {"universe": [{"name": "ETH", "szDecimals": 4}]},
        "allMids": {"ETH": "2000"},
        "spotMeta": {"tokens": [], "universe": []},
        "userRole": {"role": "agent", "data": {"user": address}},
        "clearinghouseState": {
            "withdrawable": "500",
            "assetPositions": [],
            "marginSummary": {"accountValue": "500", "totalMarginUsed": "0"},
        },
        "historicalOrders": [],
        "userFills": [],
        "openOrders": [dict(coin="ETH", oid=123, sz="0.01", limitPx="1900", side="B")],
    }
    submitted = []

    def read(name, dex=None):
        # Builder-dex reads fall back to the main-dex fixture unless set per dex.
        return info.get((name, dex), info[name])

    def fake(self, url_path, payload=None):
        assert self.base_url == "https://api.hyperliquid-testnet.xyz"
        if url_path == "/info":
            return read(payload["type"], payload.get("dex") or None)
        assert (
            url_path == "/exchange" and payload["signature"] and payload["expiresAfter"]
        )
        submitted.append(payload["action"])
        if payload["action"]["type"] in info.get("replies", {}):
            return info["replies"][payload["action"]["type"]]
        if payload["action"]["type"] == "order":
            raise TimeoutError()
        return {"status": "ok", "response": {"data": {"statuses": ["success"]}}}

    monkeypatch.setattr(API, "post", fake)
    monkeypatch.setattr(testnet, "info", lambda name, **kw: read(name, kw.get("dex")))
    cfg = {}
    monkeypatch.setattr(testnet, "credentials", lambda *args: cfg or None)
    return address, cfg, info, submitted


def test_sdk_signing_timeout_partial_duplicate_and_cancellation(
    clients, exchange, monkeypatch
):
    a, b = clients
    address, cfg, info, submitted = exchange
    post(a, "wallet", address=address)
    assert a.get(P + "account").json()["equity"] == "500"
    assert b.get(P + "account").status_code == 409
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20, limit=2000)
    model(monkeypatch, order, "Order card ready")
    (draft,) = post(a, "chat", question="Prepare a Testnet ETH buy")["actions"]
    assert draft["state"] == "review" and not submitted
    approval = dict(id=draft["id"], operation="confirm")
    assert b.post(P + "trade", json=approval).status_code == 404
    assert a.post(P + "trade", json=approval).status_code == 403 and not submitted
    cfg["agentKey"] = Account.create().key
    for _ in range(2):
        assert post(a, "trade", **approval)["state"] == "unknown"
    assert len(submitted) == 1
    assert submitted[0]["orders"][0]["c"] == "0x" + UUID(draft["id"]).hex
    info["orderStatus"] = dict(
        status="order", order=dict(status="open", order=dict(oid=123, sz="0.006"))
    )
    fill = dict(oid=123, tid=11, sz="0.004", px="1999")
    info["userFills"] = [fill, fill]
    with database.connect() as db:
        db.execute("UPDATE trade_requests SET updated=now()-interval '31 seconds'")
    worker.orders.due_reconciliation()
    assert op(a)["trades"][0]["state"] == "partial"
    approval["operation"] = "reconcile"
    partial = post(a, "trade", **approval)
    assert partial["result"]["totalSz"] == "0.004"
    assert len([e for e in op(a)["events"] if e["title"].endswith("partial")]) == 1
    # The first partial fill has fallen out of the response window.
    info["userFills"] = [dict(oid=123, tid=12, sz="0.006", px="1998")]
    info["orderStatus"]["order"].update(status="filled", order=dict(oid=123, sz="0"))
    assert post(a, "trade", **approval)["result"]["avgPx"] == "1998.4"
    cancel = post(a, "prepare", kind="cancel", oid="123")
    assert (
        post(a, "trade", operation="confirm", id=cancel["id"])["state"] == "cancelled"
    )
    assert [s["type"] for s in submitted] == ["order", "cancel"]
    assert not op(b)["trades"]


def test_shorts_and_builder_dex_orders(clients, exchange, monkeypatch):
    a, _ = clients
    address, cfg, info, submitted = exchange
    cfg["agentKey"] = Account.create().key
    post(a, "wallet", address=address)
    nvda = dict(
        coin="xyz:NVDA",
        base="NVDA",
        kind="perp",
        dex="xyz",
        collateral="USDC",
        maxLeverage=20,
        szDecimals=3,
        isolatedOnly=False,
        delisted=False,
    )
    rows = markets.directory() + [nvda]
    monkeypatch.setattr(markets, "directory", lambda: rows)

    def confirm(**order):
        row = post(a, "prepare", kind="order", usd=20, **order)
        return row, post(a, "trade", operation="confirm", id=row["id"])

    # A sell with reduce false opens a short; it is not a reduce-only exit.
    short, result = confirm(symbol="ETH", side="sell", reduce=False)
    assert short["spec"]["reduceOnly"] is False and result["state"] == "unknown"
    sent = submitted[-1]["orders"][0]
    assert sent["b"] is False and sent["r"] is False
    # Closing a short needs a short position.
    _, result = confirm(symbol="ETH", side="buy", reduce=True)
    assert result["state"] == "rejected" and "position" in result["result"]["reason"]
    # Builder-dex margin is separate, and the SDK maps the coin to its own asset id.
    info["allMids"] = info["allMids"] | {"xyz:NVDA": "200"}
    info[("meta", "xyz")] = {"universe": [{"name": "xyz:NVDA", "szDecimals": 3}]}
    info["perpDexs"] = [None, {"name": "xyz"}]
    info[("clearinghouseState", "xyz")] = info["clearinghouseState"] | {
        "withdrawable": "0"
    }
    order, result = confirm(symbol="xyz:NVDA", side="buy")
    assert order["spec"]["dex"] == "xyz" and result["state"] == "rejected"
    assert "xyz dex" in result["result"]["reason"]
    info[("clearinghouseState", "xyz")]["withdrawable"] = "500"
    count = len(submitted)
    _, result = confirm(symbol="xyz:NVDA", side="buy")
    assert result["state"] == "unknown" and len(submitted) == count + 1
    assert submitted[-1]["orders"][0]["a"] == 110000


def test_tracked_task_places_its_approved_order_once_then_ends(
    clients, exchange, monkeypatch
):
    a, b = clients
    address, cfg, info, submitted = exchange
    alert = dict(kind="alert", symbol="ETH", threshold=100, direction="above")
    order = alert | dict(side="buy", usd=20, lasts="today")
    assert a.post(P + "prepare", json=alert | dict(side="buy")).status_code == 422
    post(a, "wallet", address=address)
    model(monkeypatch, prepare(**order), "Done.")
    reply = post(a, "chat", question="If ETH is above 100 today, buy $20")
    approval = reply["approval"]
    assert approval["kind"] == "alert" and op(a)["items"][0]["state"] == "draft"
    # The approval starts the task; the dialog is the only confirmation.
    post(a, "chat/approve", run=approval["run"], approve=True)
    (job,) = op(a)["items"]
    assert job["state"] == "active" and job["result"]["expiresAt"].endswith("+00:00")
    command(b, post(b, "prepare", **order))  # b has no Testnet address.
    monkeypatch.setattr(signals, "quote", lambda s: ("2000", "fixture"))
    cfg["agentKey"] = Account.create().key
    assert worker.once() and worker.once()
    (trade,) = op(a)["trades"]
    # The fixture exchange times out, so the receipt is reconciled later, never resent.
    assert trade["state"] == "unknown" and len(submitted) == 1
    assert op(a)["items"][0]["state"] == "completed"
    fired = [e["title"] for e in op(a)["events"] if "USD" in e["title"]]
    assert fired == ["ETH · 2000 USD · Testnet order unknown"]
    assert any("order not placed" in e["title"] for e in op(b)["events"])
    assert not op(b)["trades"] and not worker.once()
    # A retried run for the same task never sends a second order.
    leased = dict(job, owner=UUID(post(a, "identity")["id"]), session_id=None)
    again, _ = orders.triggered(leased, {}, "t", {})
    assert "already placed" in again and len(submitted) == 1


def test_tracked_task_expires_and_cancels(clients, monkeypatch):
    a, _ = clients
    alert = dict(kind="alert", symbol="ETH", threshold=1, direction="below")
    job = command(a, post(a, "prepare", **alert, lasts="today"))
    end = op(a)["items"][0]["result"]["expiresAt"]
    # A price check that does not trigger must keep the deadline.
    monkeypatch.setattr(signals, "quote", lambda s: ("2000", "fixture"))
    assert worker.once()
    assert op(a)["items"][0]["result"]["expiresAt"] == end
    with database.connect() as db:
        db.execute("UPDATE work_items SET due=now()")
        db.execute(
            "UPDATE work_items SET result=jsonb_set(result,'{expiresAt}',"
            "to_jsonb((now()-interval '1 minute')::text))"
        )
    monkeypatch.setattr(signals, "quote", lambda s: pytest.fail("expired"))
    assert worker.once() and op(a)["items"][0]["state"] == "expired"
    other = command(a, post(a, "prepare", **alert))
    assert command(a, other, "cancel")["state"] == "cancelled"
    assert (
        a.post(
            P + "command", json=dict(id=job["id"], revision=99, action="cancel")
        ).status_code
        == 409
    )


def test_revoked_changed_expired_and_risk_checks(clients, exchange):
    a, _ = clients
    address, cfg, info, submitted = exchange
    cfg["agentKey"] = Account.create().key
    post(a, "wallet", address=address)

    def draft(side="buy", usd=25):
        row = post(a, "prepare", kind="order", symbol="ETH", side=side, usd=usd)
        return dict(id=row["id"], operation="confirm")

    assert post(a, "trade", **draft("sell"))["state"] == "rejected"
    assert post(a, "trade", **draft(usd=125))["state"] == "rejected"
    order = draft()
    info["allMids"]["ETH"] = "2200"
    assert post(a, "trade", **order)["state"] == "rejected"
    cancel = post(a, "prepare", kind="cancel", oid="123")
    info["openOrders"][0]["sz"] = "0.001"
    assert post(a, "trade", operation="confirm", id=cancel["id"])["state"] == "rejected"
    info["userRole"] = {"role": "missing"}
    assert post(a, "trade", **draft())["state"] == "rejected"
    expired = draft()
    with database.connect() as db:
        db.execute("UPDATE trade_requests SET expires=now()")
    assert a.post(P + "trade", json=expired).status_code == 409
    changed = draft()
    post(a, "wallet", address="0x" + "2" * 40)
    assert a.post(P + "trade", json=changed).status_code == 409
    assert not submitted


def test_strategy_order_attribution_exit_and_pause(clients, exchange, monkeypatch):
    from datetime import UTC, datetime, timedelta

    a, b = clients
    address, cfg, info, submitted = exchange
    cfg["agentKey"] = Account.create().key
    uid = UUID(post(a, "identity")["id"])
    post(a, "wallet", address=address)
    spec = python_plan().model_dump() | dict(symbol="ETH", amount=25)
    strategy = work.add(uid, "strategy", spec, "private")
    job = work.change(uid, strategy["id"], "start")
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    result = job["result"] | dict(through=yesterday, last=yesterday, canEnter=True)
    leased = work.claim()
    monkeypatch.setattr(
        market_data, "series", lambda *a: pytest.fail("already current")
    )
    updated, _, _ = strategies.evaluate(leased | dict(result=result))
    assert updated["price"] == "2000"
    work.finish(leased, updated)
    buy = dict(kind="order", side="buy", strategy=str(job["id"]), symbol="ETH", usd=25)
    assert b.post(P + "prepare", json=buy).status_code == 409
    buy_order = post(a, "prepare", **buy)
    assert a.post(P + "prepare", json=buy).status_code == 409

    def refuse(row):
        raise testnet.Refused("Quote changed. Review again")

    monkeypatch.setattr(testnet, "submit", refuse)
    refused = post(a, "trade", operation="confirm", id=buy_order["id"])
    assert refused["state"] == "rejected"
    # Nothing reached the exchange, so the same signal can be reviewed again.
    buy_order = post(a, "prepare", **buy)

    def fill(row):
        return "filled", dict(totalSz=row["draft"]["quantity"], avgPx="1990", oid=12)

    monkeypatch.setattr(testnet, "submit", fill)
    post(a, "trade", operation="confirm", id=buy_order["id"])
    pnl = op(a)["items"][0]["testnet"]
    assert float(pnl["net"]) == pytest.approx(float(pnl["quantity"]) * 10)
    assert float(pnl["due"]) == 0
    sell = buy | dict(side="sell")
    assert a.post(P + "prepare", json=sell).status_code == 409
    with database.connect() as db:
        db.execute("UPDATE trade_requests SET created=now()-interval '3 days'")
    close = post(a, "prepare", **sell)
    assert close["spec"]["reduceOnly"]
    assert close["spec"]["quantity"] == pnl["quantity"]
    work.change(uid, strategy["id"], "pause")
    assert (
        a.post(P + "trade", json=dict(operation="confirm", id=close["id"])).status_code
        == 409
    )
    assert not submitted


def test_worker_failures_recover_and_stop(clients, monkeypatch):
    a, _ = clients
    model(monkeypatch, backtest(), "Backtest card ready")
    key = post(a, "chat", question="experiment")["id"]
    path = "runs/" + key
    post(a, path)

    def missing(*args):
        raise market_data.MissingData()

    monkeypatch.setattr(market_data, "series", missing)
    for state in ("Running", "Running", "Needs data"):
        force_due()
        assert worker.once() and not worker.once()
        assert a.get(P + path).json()["status"] == state


def test_trade_dialog_runs_once_and_decline_sends_nothing(
    clients, exchange, monkeypatch
):
    a, b = clients
    address, cfg, info, submitted = exchange
    cfg["agentKey"] = Account.create().key
    post(a, "wallet", address=address)
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    model(monkeypatch, order, "Sent; the receipt is pending.")
    reply = post(a, "chat", question="buy $20 of ETH")
    assert reply["actions"][0]["state"] == "review" and not submitted
    body = dict(run=reply["approval"]["run"], approve=True)
    assert b.post(P + "chat/approve", json=body).status_code == 404
    done = post(a, "chat/approve", **body)
    assert done["answer"].startswith("Sent") and len(submitted) == 1
    # A double click or a replayed request never sends a second order.
    assert a.post(P + "chat/approve", json=body).status_code == 409
    model(monkeypatch, order, "Not sent, as you asked.")
    run = post(a, "chat", question="buy again")["approval"]["run"]
    post(a, "chat/approve", run=run, approve=False)
    assert len(submitted) == 1
    latest = op(a)["trades"][0]
    assert latest["state"] == "rejected" and "Declined" in latest["result"]["reason"]


def test_close_tpsl_modify_cancel_all_and_leverage(clients, exchange):
    a, _ = clients
    address, cfg, info, submitted = exchange
    cfg["agentKey"] = Account.create().key
    post(a, "wallet", address=address)

    def run(**action):
        row = post(a, "prepare", **action)
        return row, post(a, "trade", operation="confirm", id=row["id"])

    close = dict(kind="close", symbol="ETH")
    assert a.post(P + "prepare", json=close).status_code == 422  # No position.
    short = {"position": {"coin": "ETH", "szi": "-0.004"}}
    info["clearinghouseState"]["assetPositions"] = [short]
    row, _ = run(**close)
    # Closing a short buys back the whole size, reduce-only, even below $10.
    assert row["spec"]["side"] == "buy" and row["spec"]["quantity"] == "0.004"
    sent = submitted[-1]["orders"][0]
    assert sent["b"] is True and sent["r"] is True and sent["s"] == "0.004"
    stop = dict(kind="tpsl", symbol="ETH", tpsl="sl")
    refused = a.post(P + "prepare", json=stop | dict(trigger=1900))
    assert refused.status_code == 422 and "above" in refused.json()["detail"]
    run(**stop, trigger=2100)
    trigger = submitted[-1]["orders"][0]["t"]["trigger"]
    assert trigger["tpsl"] == "sl" and trigger["isMarket"] and trigger["triggerPx"]
    info["replies"] = {
        "batchModify": {
            "status": "ok",
            "response": {"data": {"statuses": [{"resting": {"oid": 124}}]}},
        },
        "updateLeverage": {"status": "ok", "response": {"type": "default"}},
    }
    row, result = run(kind="modify", oid="123", limit=1950, usd=20)
    assert result["state"] == "resting" and submitted[-1]["type"] == "batchModify"
    assert row["spec"]["side"] == "buy" and float(row["spec"]["price"]) == 1950
    _, result = run(kind="cancel_all")
    assert result["state"] == "cancelled" and result["result"]["count"] == 1
    _, result = run(kind="leverage", symbol="ETH", leverage=5, cross=False)
    assert result["state"] == "applied"
    assert submitted[-1] | {} == dict(
        type="updateLeverage", asset=0, isCross=False, leverage=5
    )
    too_high = dict(kind="leverage", symbol="ETH", leverage=50)
    assert a.post(P + "prepare", json=too_high).status_code == 422


def test_approved_strategy_places_its_own_testnet_orders(
    clients, exchange, monkeypatch
):
    from datetime import UTC, datetime, timedelta

    a, _ = clients
    address, cfg, info, submitted = exchange
    uid = UUID(post(a, "identity")["id"])
    post(a, "wallet", address=address)
    spec = python_plan().model_dump() | dict(symbol="ETH", amount=25)
    exp = work.add(uid, "experiment", spec, "s")
    with database.connect() as db:
        db.execute(
            """UPDATE work_items SET state='completed',
            result='{"result":{"fills":[{"day":1}]}}' WHERE id=%s""",
            (exp["id"],),
        )
    publish = prepare(kind="publish", target=str(exp["id"]), capital=100, usd=25)
    model(monkeypatch, publish, "Running on Testnet.")
    reply = post(a, "chat", question="run it on Testnet", session_id="s")
    assert reply["approval"]["kind"] == "strategy"
    post(a, "chat/approve", run=reply["approval"]["run"], approve=True)
    (strategy,) = [x for x in op(a)["items"] if x["kind"] == "strategy"]
    assert strategy["state"] == "active"
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()

    def signal(job):
        fresh = dict(through=yesterday, last=yesterday, canEnter=True, price="2000")
        return job["result"] | fresh, "ETH · buy", {}

    monkeypatch.setattr(strategies, "evaluate", signal)
    force_due()
    assert worker.once() and not submitted  # Signing is off: simulated only.
    cfg["agentKey"] = Account.create().key
    for _ in range(2):
        force_due()
        assert worker.once()
    # One order per signal; the next run waits for its receipt instead of resending.
    (trade,) = op(a)["trades"]
    assert trade["strategy"] == strategy["id"] and len(submitted) == 1
    assert submitted[0]["orders"][0]["b"] is True


@pytest.mark.parametrize("approve", [True, False])
def test_stale_dialog_cannot_start_or_cancel_revised_strategy(
    clients, monkeypatch, approve
):
    a, _ = clients
    uid = UUID(post(a, "identity")["id"])
    exp = work.add(uid, "experiment", python_plan().model_dump(), "s")
    with database.connect() as db:
        db.execute(
            """UPDATE work_items SET state='completed',
            result='{"result":{"fills":[{"day":1}]}}' WHERE id=%s""",
            (exp["id"],),
        )
    action = dict(kind="publish", target=str(exp["id"]), capital=1000, usd=25)
    model(monkeypatch, prepare(**action), "Reviewed.")
    reply = post(a, "chat", question="publish", session_id="s")
    fresh = post(a, "prepare", **(action | dict(usd=50)))
    response = a.post(
        P + "chat/approve", json=dict(run=reply["approval"]["run"], approve=approve)
    )
    assert response.status_code == 409
    with database.connect() as db:
        row = work.item(db, uid, fresh["id"])
    assert row["state"] == "draft" and row["spec"]["amount"] == 50


@pytest.mark.parametrize("change", ["cancel", "expire", "lease", "cancel_after_draft"])
def test_alert_rechecked_before_submission(clients, exchange, monkeypatch, change):
    a, _ = clients
    address, cfg, _, submitted = exchange
    post(a, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    job = command(
        a,
        post(
            a,
            "prepare",
            kind="alert",
            symbol="ETH",
            threshold=100,
            direction="above",
            side="buy",
            usd=20,
            lasts="24h",
        ),
    )

    def quote(symbol):
        if change == "cancel":
            command(a, job, "cancel")
        elif change == "expire":
            with database.connect() as db:
                db.execute(
                    "UPDATE work_items SET result=jsonb_set(result,'{expiresAt}',"
                    "to_jsonb((now()-interval '1 minute')::text))"
                )
        elif change == "lease":
            force_due()
        return "2000", "fixture"

    original = orders.prepare

    def prepare_then_cancel(*args):
        card = original(*args)
        command(a, job, "cancel")
        return card

    if change == "cancel_after_draft":
        monkeypatch.setattr(orders, "prepare", prepare_then_cancel)
    monkeypatch.setattr(signals, "quote", quote)
    assert worker.once() and not submitted
    assert (
        op(a)["items"][0]["state"]
        == dict(
            cancel="cancelled",
            expire="expired",
            lease="active",
            cancel_after_draft="cancelled",
        )[change]
    )


def test_long_idea_keeps_lease_while_worker_checks_alerts(clients, monkeypatch):
    from threading import Event, Thread

    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    job = work.add(owner, "idea", {})
    work.change(owner, job["id"], "start")
    running, release, checked, reconciled, stop = (Event() for _ in range(5))
    claims = []

    def slow_idea(row):
        claims.append(row)
        running.set()
        release.wait(15)
        return {"verdict": "mixed"}, "Finished idea", {}

    def quote(symbol):
        checked.set()
        return "2000", "fixture"

    def reconcile():
        if running.is_set() and not release.is_set():
            reconciled.set()

    monkeypatch.setattr(worker.ideas, "run", slow_idea)
    monkeypatch.setattr(signals, "quote", quote)
    monkeypatch.setattr(orders, "due_reconciliation", reconcile)
    thread = Thread(target=worker.run, args=(stop,))
    thread.start()
    try:
        assert running.wait(5)
        # Simulate 150 seconds elapsed on the lease without a wall-clock sleep.
        with database.connect() as db:
            db.execute(
                "UPDATE work_items SET lease_until=lease_until-interval '150 seconds' "
                "WHERE id=%s",
                (job["id"],),
            )
        assert work.claim() is None
        command(
            a,
            post(
                a,
                "prepare",
                kind="alert",
                symbol="ETH",
                threshold=100,
                direction="above",
            ),
        )
        assert checked.wait(5) and reconciled.wait(7)
    finally:
        release.set()
        stop.set()
        thread.join(10)
    assert not thread.is_alive() and len(claims) == 1
    with database.connect() as db:
        row = work.item(db, owner, job["id"])
    assert row["state"] == "completed" and row["result"]["verdict"] == "mixed"
    assert not work.finish(claims[0], {}, "late")
