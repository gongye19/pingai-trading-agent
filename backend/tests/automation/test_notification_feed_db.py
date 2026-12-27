"""Business outcomes share audit ids but have independent pagination and read state."""

from datetime import datetime
from uuid import UUID, uuid4

import pytest

from app import database, worker
from app.automation import signals, work
from tests.support.workspace import command, force_due, op, post, wait_for_job


def test_report_page_is_independent_and_start_survives_audit_churn(
    clients, monkeypatch
):
    a, b = clients
    owner = UUID(post(a, "identity")["id"])
    draft = post(a, "prepare", kind="task", query="NVDA", source="Hacker News")
    assert op(a)["items"][0]["startedAt"] is None
    active = command(a, draft)
    item = op(a)["items"][0]
    assert datetime.fromisoformat(item["startedAt"]) >= datetime.fromisoformat(
        item["created"]
    )
    assert op(a)["notifications"] == []
    monkeypatch.setattr(signals, "headlines", lambda *args: [])
    wait_for_job(worker.once)
    (first,) = op(a)["notifications"]
    assert first["detail"]["newCount"] == 0 and first["unread"]
    command(a, command(a, active, "pause"), "resume")
    with database.connect() as db:
        for n in range(100):
            work.event(
                db,
                owner,
                item["id"],
                "task",
                f"report {n}",
                {"items": []},
                notification={},
            )
        for _ in range(102):
            work.event(db, owner, item["id"], "task", "run")
    snapshot = op(a)
    assert {e["title"] for e in snapshot["events"]} == {"run"}
    assert [e["title"] for e in snapshot["notifications"]] == [
        f"report {n}" for n in reversed(range(100))
    ]
    assert snapshot["unread"] == 101
    for field in ("created", "startedAt"):
        assert snapshot["items"][0][field] == item[field]
    post(b, "read", id=first["id"])
    post(b, "read")
    assert op(b)["notifications"] == [] and op(a)["unread"] == 101
    for _ in range(2):
        post(a, "read", id=first["id"])
    assert op(a)["unread"] == 100
    for _ in range(2):
        post(a, "read")
    assert op(a)["unread"] == 0
    assert not any(e["unread"] for e in op(a)["notifications"])


def test_direct_observation_and_failure_recovery(clients, monkeypatch):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    work.start_observation(
        owner, "alert", dict(symbol="ETH", direction="above", threshold=10), "s"
    )
    (item,) = op(a)["items"]
    assert item["startedAt"] == item["created"]

    def outage(*args):
        raise TimeoutError

    for quote in (outage, outage, lambda _: ("1", "fixture"), outage):
        monkeypatch.setattr(signals, "quote", quote)
        force_due()
        wait_for_job(worker.once)
    snapshot = op(a)
    assert len(snapshot["notifications"]) == snapshot["unread"] == 2
    assert all(n["detail"]["reason"] for n in snapshot["notifications"])


@pytest.mark.parametrize("kind", ["experiment", "idea"])
def test_terminal_results_not_retry_attempts(clients, kind):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    for error in (None, "Source or calculation unavailable"):
        row = work.add(owner, kind, {}, "s")
        work.change(owner, row["id"], "start")
        job = wait_for_job(work.claim)
        if error:
            assert work.finish(job, {}, error, error=error)
            force_due()
            job = wait_for_job(work.claim)
        title = error or "Research complete"
        outcome = "failed" if error else "completed"
        assert work.finish(job, {}, title, error=error, terminal=outcome)
        assert not work.finish(job, {}, title, error=error, terminal=outcome)
    snapshot = op(a)
    failed, completed = snapshot["notifications"]
    assert failed["detail"]["reason"] and completed["title"] == "Research complete"
    assert snapshot["unread"] == 2


def test_simulation_uses_new_ledger_entries_not_signals(clients):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    spec = dict(symbol="ETH", executionMode="simulation")
    row = work.add(owner, "strategy", spec)
    work.change(owner, row["id"], "start")
    first = wait_for_job(work.claim)
    signal = dict(last="2026-10-10", pending=True, changes=[])
    work.finish(first, signal, "ETH · 2026-10-10 · buy", {"price": "100"})
    assert not op(a)["notifications"]
    entry = dict(day="2026-10-11", side="buy", price="101")
    for _ in range(2):
        force_due()
        work.finish(wait_for_job(work.claim), dict(last=entry["day"], changes=[entry]))
    (notice,) = op(a)["notifications"]
    assert "Simulation" in notice["title"] and "Testnet" not in notice["title"]
    assert notice["detail"] == {"changes": [entry], "executionMode": "simulation"}


def test_conditional_order_one_notification_per_status(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    card = post(
        a,
        "prepare",
        kind="alert",
        symbol="ETH",
        threshold=100,
        direction="above",
        side="buy",
        usd=20,
    )
    command(a, card)
    monkeypatch.setattr(signals, "quote", lambda _: ("2000", "fixture"))
    wait_for_job(worker.once)
    snapshot = op(a)
    (notice,) = snapshot["notifications"]
    assert notice["detail"]["status"] == "unknown"
    assert notice["detail"]["alert"] == card["id"]
    assert notice["ref"] == snapshot["trades"][0]["id"]
    assert any(e["detail"].get("trade") == notice["ref"] for e in snapshot["events"])
    info["orderStatus"] = dict(
        status="order", order=dict(status="open", order=dict(oid=10, sz="0.005"))
    )
    for tid in (1, 2):
        info["userFills"].append(dict(oid=10, tid=tid, sz="0.002", px="2000"))
        post(a, "trade", id=notice["ref"], operation="reconcile")
        if tid == 1:
            post(a, "read")
    snapshot = op(a)
    assert [e["detail"]["status"] for e in snapshot["notifications"]] == [
        "partial",
        "unknown",
    ]
    assert snapshot["unread"] == 0 and len(submitted) == 1


def test_migrate_historical_read_state_and_linked_results(clients):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    trade, alert = uuid4(), uuid4()
    with database.connect() as db:
        # Shadow the test schema's real events only for this connection.
        db.execute(
            "CREATE TEMP TABLE work_events (LIKE work_events "
            "INCLUDING IDENTITY INCLUDING DEFAULTS)"
        )
        db.execute("ALTER TABLE pg_temp.work_events DROP COLUMN notification")
        db.execute(
            """INSERT INTO work_events(owner,ref,kind,title,detail,unread) VALUES
            (%s,%s,'trade','Testnet · filled','{}',false),
            (%s,%s,'trade','Testnet · filled','{}',false),
            (%s,%s,'alert','linked',jsonb_build_object('hit',true,'trade',%s::text),true),
            (%s,%s,'task','read report','{"items":[]}',false),
            (%s,%s,'strategy','signal','{"net":"50"}',true),
            (%s,%s,'experiment','ETH · completed','{}',false)""",
            (
                owner,
                trade,
                owner,
                trade,
                owner,
                alert,
                trade,
                owner,
                uuid4(),
                owner,
                uuid4(),
                owner,
                uuid4(),
            ),
        )
        db.execute((database.ROOT / "migrations/006_notifications.sql").read_text())
        _, events, feed, count = work.overview(db, owner)
        assert len(events) == 6 and len(feed) == 3 and count == 1
        assert [e["title"] for e in feed] == [
            "ETH · completed",
            "read report",
            "Testnet · filled",
        ]
        assert feed[-1]["detail"]["status"] == "filled" and feed[-1]["unread"]
