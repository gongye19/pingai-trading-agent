"""One trading notification per actual outcome, independent of audit activity."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app import worker
from app.automation import signals, work
from app.market import market_data
from tests.support.models import bars, feed
from tests.support.proposals import proposal
from tests.support.workspace import command, op, post, wait_for_job

BUY = dict(symbol="ETH", side="buy", usd=20)
WATCH = BUY | dict(kind="alert", threshold=100, direction="above", lasts="24h")


def receipt(event, trade):
    assert event["kind"] == "trade" and event["ref"] == trade["id"]
    assert event["detail"]["status"] == trade["state"]


def test_split_fill_updates_notify_once_per_state(clients, signed_exchange):
    a, b = clients
    _, _, info, sent = signed_exchange
    card = post(a, "prepare", kind="order", limit=2000, **BUY)
    unknown = post(a, "trade", id=card["id"], operation="confirm")
    assert unknown["state"] == "unknown"
    (first,) = op(a)["notifications"]
    receipt(first, unknown)
    post(a, "read", id=first["id"])
    info["orderStatus"] = dict(
        status="order",
        order=dict(status="filled", order=dict(oid=90, origSz="0.01", sz="0")),
    )
    query = dict(id=card["id"], operation="reconcile")
    for tid, size, expected in [
        (4, "0.003", "partial"),
        (5, "0.002", "partial"),
        (6, "0.005", "filled"),
    ]:
        fill = dict(oid=90, tid=tid, sz=size, px="1999")
        info["userFills"] = [fill, fill]
        trade = post(a, "trade", **query)
        assert trade["state"] == expected
    data = op(a)
    final, partial, old = data["notifications"]
    receipt(final, trade)
    receipt(partial, trade | {"state": "partial"})
    assert old == first | {"unread": False}
    assert data["unread"] == 2 and len(sent) == 1
    assert not op(b)["notifications"] and op(b)["unread"] == 0


@pytest.mark.parametrize("status", ["filled", "rejected", "unknown"])
def test_conditional_receipt_replaces_trigger_summary(
    clients, signed_exchange, monkeypatch, status
):
    a, _ = clients
    _, _, info, sent = signed_exchange
    if status != "unknown":
        outcome = dict(filled=dict(oid=18, avgPx="2000", totalSz="0.0099"))
        if status == "rejected":
            outcome = dict(error="Order refused")
        info["replies"] = {
            "order": {"status": "ok", "response": {"data": {"statuses": [outcome]}}}
        }
    alert = command(a, post(a, "prepare", **WATCH))
    monkeypatch.setattr(signals, "quote", lambda _: ("2000", "fixed"))
    wait_for_job(worker.once)
    data = op(a)
    (trade,) = data["trades"]
    assert trade["state"] == status and len(sent) == 1
    (event,) = data["notifications"]
    receipt(event, trade)
    assert event["detail"]["alert"] == alert["id"]
    assert data["unread"] == 1 and not worker.once()


@pytest.mark.parametrize("end", ["expired", "revoked"])
def test_conditional_without_receipt_notifies_the_watch(
    clients, signed_exchange, monkeypatch, end
):
    a, _ = clients
    _, cfg, _, sent = signed_exchange
    alert = command(a, post(a, "prepare", **WATCH))
    if end == "expired":
        monkeypatch.setattr(work, "expired", lambda job: True)
    else:
        cfg.clear()
    monkeypatch.setattr(signals, "quote", lambda _: ("2000", "fixed"))
    wait_for_job(worker.once)
    data = op(a)
    assert not sent and all(t["state"] == "rejected" for t in data["trades"])
    (event,) = data["notifications"]
    assert (
        data["unread"] == 1 and event["kind"] == "alert" and event["ref"] == alert["id"]
    )


def run_strategy(a, monkeypatch, mode, usd):
    spec = proposal(a, "ETH") | dict(executionMode=mode, usd=usd)
    draft = post(a, "prepare", **spec)
    yesterday = datetime.now(UTC) - timedelta(days=1)

    class Start(datetime):
        @classmethod
        def now(cls, tz):
            return yesterday.astimezone(tz)

    with monkeypatch.context() as clock:
        clock.setattr(work, "datetime", Start)
        active = command(a, draft)
    series = bars()
    delta = yesterday.date() - series[-1].day
    history = [replace(b, day=b.day + delta) for b in series]
    monkeypatch.setattr(market_data, "series", feed(history))
    wait_for_job(worker.once)
    assert op(a)["items"][0]["result"]["canEnter"]
    return active, history


@pytest.mark.parametrize("usd", [10, 25])
def test_strategy_has_one_receipt_or_one_refusal_per_signal(
    clients, signed_exchange, monkeypatch, usd
):
    a, _ = clients
    active, _ = run_strategy(a, monkeypatch, "testnet", usd)
    command(a, active, "run")
    wait_for_job(worker.once)
    data = op(a)
    (event,) = data["notifications"]
    assert data["unread"] == 1
    if usd == 10:  # Rounded notional falls below the venue minimum.
        assert not signed_exchange[-1]
        assert event["kind"] == "strategy" and event["ref"] == active["id"]
    else:
        (trade,) = data["trades"]
        assert len(signed_exchange[-1]) == 1
        receipt(event, trade)
        assert event["detail"]["strategy"] == active["id"]


def test_simulation_reports_next_open_once_not_the_signal(clients, monkeypatch):
    a, _ = clients
    active, history = run_strategy(a, monkeypatch, "simulation", 25)
    assert not op(a)["notifications"] and not op(a)["unread"]
    last = history[-1]
    history.append(replace(last, day=last.day + timedelta(days=1)))
    for _ in range(2):
        active = command(a, active, "run")
        wait_for_job(worker.once)
        data = op(a)
        assert len(data["items"][0]["result"]["changes"]) == 1
        assert not data["trades"] and data["unread"] == 1
        (event,) = data["notifications"]
        assert event["kind"] == "strategy" and event["ref"] == active["id"]
        assert event["detail"]["executionMode"] == "simulation"
