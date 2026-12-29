"""A missing reply or exchange acknowledgement is not permission to buy again."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from threading import Event

from starlette.requests import Request

from app import worker
from app.api import research
from app.automation import signals, work
from app.contracts import Decision
from app.conversation import streaming
from app.execution import testnet
from tests.support.http import NDJSON
from tests.support.readings import from_action
from tests.support.readings import read as read_as
from tests.support.streaming import streamed
from tests.support.workspace import P, force_due, model, op, post, prepare, wait_for_job


def evidence(client, monkeypatch, session):
    seen = model(monkeypatch, "请核对回执。")
    reply = post(client, "chat", session_id=session, question="这笔成交依据是什么？")
    assert not reply["actions"] and not reply["approval"]
    data = json.loads(seen[0][0].parts[0].content)["context"]
    rows = data["decisionRecords"]
    assert {(r["id"], r["state"]) for r in rows} == {
        (r["id"], r["state"]) for r in reply["evidence"]
    }
    return {r["kind"]: r for r in rows}


def test_approval_disconnect_timeout_then_split_fills(
    clients, signed_exchange, monkeypatch
):
    a, b = clients
    _, _, info, submitted = signed_exchange
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20, limit=2000)
    model(monkeypatch, order, "请复核。")
    reply = post(
        a, "chat", session_id="trade", question="现在限价2000美元买入20美元ETH"
    )
    card = reply["approval"]
    choice = dict(run=card["run"], approve=True)
    assert b.post(P + "chat/approve", json=choice).status_code == 404
    assert not submitted

    # TestClient buffers the entire stream. Consume the real route iterator so
    # we can close it before the exchange responds, without cancelling the order.
    streamed(monkeypatch, ["结果待核实。"])
    disconnected = Event()
    submit = testnet.submit

    def delayed(row):
        assert disconnected.wait(5), "The reader should disconnect during submission"
        return submit(row)

    monkeypatch.setattr(testnet, "submit", delayed)

    async def read_until_submission():
        headers = a.build_request("POST", P + "chat/approve", headers=NDJSON).headers
        raw = [(k.lower(), v) for k, v in headers.raw]
        request = Request({"type": "http", "headers": raw})
        response = await research.approve(Decision(**choice), request)
        body = response.body_iterator
        try:
            async for line in body:
                event = json.loads(line)
                if event.get("action") == "send_trade" and event["status"] == "start":
                    break
            else:
                raise AssertionError("Missing trade submission progress")
        finally:
            await body.aclose()
            disconnected.set()
            await asyncio.gather(*streaming.running)

    asyncio.run(read_until_submission())
    assert len(submitted) == 1
    assert a.post(P + "chat/approve", json=choice).status_code == 409
    assert post(a, "trade", id=card["id"], operation="confirm")["state"] == "unknown"
    assert evidence(a, monkeypatch, "trade")["trade"]["state"] == "unknown"
    assert not evidence(b, monkeypatch, "trade")
    assert not evidence(a, monkeypatch, "elsewhere")

    info["orderStatus"] = dict(
        status="order",
        order=dict(status="filled", order=dict(oid=90, origSz="0.01", sz="0")),
    )
    first = dict(tid=4, oid=90, sz="0.004", px="1999")
    last = dict(tid=5, oid=90, sz="0.006", px="1998")
    for fills, state, size in [
        ([first, first], "partial", "0.004"),
        ([last], "filled", "0.01"),
        ([last, first], "filled", "0.01"),
    ]:
        info["userFills"] = fills
        trade = post(a, "trade", id=card["id"], operation="reconcile")
        row = evidence(a, monkeypatch, "trade")["trade"]
        assert row["id"] == card["id"] and row["state"] == trade["state"] == state
        assert row["receipt"]["totalSz"] == trade["result"]["totalSz"]
        assert Decimal(row["receipt"]["totalSz"]) == Decimal(size)
    assert Decimal(row["receipt"]["avgPx"]) == Decimal("1998.4")
    assert len(op(a)["trades"]) == len(submitted) == 1 and not op(b)["trades"]


def test_utc_trigger_equality_after_missing_open(clients, signed_exchange, monkeypatch):
    a, b = clients
    _, _, info, submitted = signed_exchange
    # Keep all three observations on one UTC day even if midnight intervenes.
    now = datetime.now(UTC)
    opening = now.replace(hour=0, minute=0, second=0, microsecond=0)

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return now.astimezone(tz)

    monkeypatch.setattr(work, "datetime", Clock)
    monkeypatch.setattr(signals, "datetime", Clock)
    terms = dict(
        kind="alert",
        symbol="ETH",
        direction="below",
        threshold=3,
        basis="utc_open",
        side="buy",
        usd=100,
        lasts="today",
    )
    model(monkeypatch, prepare(**terms), "已确认。")
    question = "今天 ETH 相对 UTC 开盘跌 3% 就买 100 美元"
    read_as(monkeypatch, from_action(question, terms))
    card = post(a, "chat", session_id="utc", question=question)["approval"]
    choice = dict(run=card["run"], approve=True)
    assert b.post(P + "chat/approve", json=choice).status_code == 404
    assert not worker.once() and not submitted
    post(a, "chat/approve", **choice)
    assert a.post(P + "chat/approve", json=choice).status_code == 409

    read = signals.hyperliquid.info
    queries = []

    def candles(name, **params):
        if name != "candleSnapshot":
            return read(name, **params)
        start = params["req"]["startTime"]
        queries.append((params["req"]["interval"], start))
        previous = dict(t=start - 86400000, o="2100")
        if not ready:
            return [previous]
        return [previous, dict(t=start, o="2000")]

    monkeypatch.setattr(signals.hyperliquid, "info", candles)
    monkeypatch.setattr(signals, "quote", lambda symbol: (price, "fixture"))
    for ready, price in [(False, "1939"), (True, "1940.01"), (True, "1940")]:
        info["allMids"]["ETH"] = price
        force_due()
        wait_for_job(worker.once)
        (item,) = op(a)["items"]
        if not ready:
            assert item["error"] and not submitted
        elif price == "1940.01":
            assert item["result"]["hit"] is False and not submitted
    assert queries == [("1d", int(opening.timestamp() * 1000))] * 3
    assert item["state"] == "completed" and item["result"]["hit"] is True
    force_due()
    assert not worker.once()
    rows = evidence(a, monkeypatch, "utc")
    assert rows["trade"]["trigger"] == "alert:" + card["id"]
    assert rows["trade"]["state"] == "unknown"
    assert rows["alert"]["samples"][-1]["hits"] == 1
    assert len(op(a)["trades"]) == len(submitted) == 1
    assert not evidence(b, monkeypatch, "utc")
