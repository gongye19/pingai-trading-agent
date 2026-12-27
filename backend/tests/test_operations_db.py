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
    return call("propose_backtest", plan=python_plan().model_dump())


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
    assert alert["status"] == "awaiting_user_confirmation"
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


def test_fired_alert_prepares_one_order_card(clients, exchange, monkeypatch):
    a, b = clients
    address, cfg, info, submitted = exchange
    alert = dict(kind="alert", symbol="ETH", threshold=100, direction="above")
    order = alert | dict(side="buy", usd=20)
    assert a.post(P + "prepare", json=alert | dict(side="buy")).status_code == 422
    post(a, "wallet", address=address)
    job = command(a, post(a, "prepare", **order))
    command(b, post(b, "prepare", **order))  # b has no Testnet address.
    monkeypatch.setattr(signals, "quote", lambda s: ("2000", "fixture"))
    assert worker.once() and worker.once()
    (trade,) = op(a)["trades"]
    assert trade["state"] == "review" and trade["spec"]["side"] == "buy"
    with database.connect() as db:
        left = db.execute(
            "SELECT expires-now() AS left FROM trade_requests WHERE id=%s",
            (trade["id"],),
        ).fetchone()["left"]
    assert 14 * 60 < left.total_seconds() <= 15 * 60
    fired = [e["title"] for e in op(a)["events"] if "USD" in e["title"]]
    assert fired == ["ETH · 2000 USD · order card ready"]
    assert any("order not prepared" in e["title"] for e in op(b)["events"])
    assert not op(b)["trades"]
    # A retried run for the same trigger never creates a second card.
    leased = dict(job, owner=UUID(post(a, "identity")["id"]), session_id=None)
    title, _ = orders.triggered(leased, {"day": "x"}, "t", {})
    again, _ = orders.triggered(leased, {"day": "x"}, "t", {})
    assert title.endswith("ready") and "already" in again
    assert not submitted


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
