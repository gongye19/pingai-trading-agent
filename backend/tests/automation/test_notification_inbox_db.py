"""Business notifications survive reading and have their own account-scoped window."""

from uuid import UUID

import pytest

from app import database, worker
from app.automation import signals, work
from app.experiments import ideas
from app.market import market_data
from tests.support.models import bars, feed, plan
from tests.support.workspace import command, force_due, op, post, wait_for_job


def inbox(client, unread):
    data = op(client)
    rows = data["notifications"]
    ids = [row["id"] for row in rows]
    assert ids == sorted(set(ids), reverse=True)
    assert data["unread"] == unread
    assert sum(row["unread"] for row in rows) <= unread
    return rows


def test_price_crossings_read_and_history_are_per_owner(clients, monkeypatch):
    a, b = clients
    prices = iter(("99", "100", "101", "98", "102"))
    monkeypatch.setattr(signals, "quote", lambda _: (next(prices), "fixed"))
    spec = dict(kind="alert", symbol="ETH", direction="above", threshold=100)
    watch = command(a, post(a, "prepare", **spec))
    watch = command(a, command(a, watch, "pause"), "resume")
    for expected in (0, 1, 1, 1, 2):
        force_due()
        wait_for_job(worker.once)
        assert len(inbox(a, expected)) == expected
    command(a, watch, "cancel")
    latest, first = inbox(a, 2)
    assert [e["detail"]["price"] for e in (latest, first)] == ["102", "100"]
    assert all(e["ref"] == watch["id"] for e in (latest, first))
    assert len(op(a)["events"]) > 2
    post(b, "read", id=latest["id"])
    post(b, "read")
    assert not inbox(b, 0)
    assert inbox(a, 2) == [latest, first]
    for _ in range(2):
        post(a, "read", id=first["id"])
        assert inbox(a, 1) == [latest, first | {"unread": False}]
    post(a, "read")
    assert inbox(a, 0) == [e | {"unread": False} for e in (latest, first)]


def test_overflow_and_noise_do_not_hide_historical_reports(clients):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    task = post(a, "prepare", kind="task", query="ETH", source="Hacker News")
    key = UUID(task["id"])
    # Recreate the previous audit format, including an already read report.
    report = dict(items=[], source="Hacker News", newCount=0)
    with database.connect() as db:
        for n in range(102):
            work.event(
                db, owner, key, "task", "ETH · 0 new / 0 results", report, n != 101
            )
        for _ in range(100):
            work.event(db, owner, key, "task", "run")
    assert {e["title"] for e in op(a)["events"]} == {"run"}
    rows = inbox(a, 101)
    assert len(rows) == 100 and all(e["detail"]["newCount"] == 0 for e in rows)
    assert not rows[0]["unread"] and all(e["unread"] for e in rows[1:])
    post(a, "read")
    assert inbox(a, 0) == [e | {"unread": False} for e in rows]


def test_task_fails_twice_recovers_with_empty_reports_then_fails(clients, monkeypatch):
    a, _ = clients
    outcomes = iter([None, None, [], [], None])

    def headlines(*args):
        result = next(outcomes)
        if result is None:
            raise TimeoutError()
        return result

    monkeypatch.setattr(signals, "headlines", headlines)
    task = command(
        a, post(a, "prepare", kind="task", query="ETH", source="Hacker News")
    )
    for expected in (1, 1, 2, 3, 4):
        force_due()
        wait_for_job(worker.once)
        rows = inbox(a, expected)
        assert len(rows) == expected
    assert all(e["kind"] == "task" and e["ref"] == task["id"] for e in rows)
    assert [e["detail"].get("newCount") for e in rows] == [None, 0, 0, None]


@pytest.mark.parametrize("kind", ["idea", "experiment"])
@pytest.mark.parametrize("failure", [False, True])
def test_only_terminal_research_results_notify(clients, monkeypatch, kind, failure):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])

    def unavailable(*args):
        raise market_data.MissingData()

    if kind == "idea":
        spec = dict(
            title="ETH",
            hypothesis="ETH rose",
            symbols=["ETH"],
            days=14,
            method="Return",
        )
        job, _ = work.start_idea(owner, spec, "session")
        detail = dict(verdict="supported")
        result = (detail | {"summary": "ETH rose"}, "Idea · ETH · supported", detail)
        monkeypatch.setattr(ideas, "run", unavailable if failure else lambda _: result)
        retries = 1
    else:
        draft = work.add(owner, kind, plan().model_dump(), "session")
        job = work.change(owner, draft["id"], "start")
        monkeypatch.setattr(
            market_data, "series", unavailable if failure else feed(bars)
        )
        retries = 2
    for _ in range(retries if failure else 0):
        wait_for_job(worker.once)
        assert not inbox(a, 0)
        force_due()
    wait_for_job(worker.once)
    (notice,) = inbox(a, 1)
    assert notice["kind"] == kind and notice["ref"] == str(job["id"])
    assert notice["unread"] and not worker.once()
    with database.connect() as db:
        state = work.item(db, owner, job["id"])["state"]
    failed = "missing" if kind == "experiment" else "failed"
    assert state == (failed if failure else "completed")
