"""The stored draft: per account and conversation, versioned, started once."""

from uuid import UUID, uuid4

import pytest

from app.conversation import drafts, task_state
from app.errors import Conflict
from tests.support.workspace import post


def owners(clients):
    return [UUID(post(c, "identity")["id"]) for c in clients]


def fresh(window=30):
    terms = {"window": {"value": {"days": window, "quote": ""}, "source": "user"}}
    return task_state.fresh("idea", "比较 BTC", terms)


def test_drafts_are_isolated_versioned_and_started_once(clients):
    a, b = owners(clients)
    first = drafts.save(a, "s", fresh(), None)
    assert first["id"] and first["state"] == "open" and first["version"] == 1
    # Another account or conversation sees nothing of it.
    assert drafts.current(b, "s") is None and drafts.current(a, "other") is None
    assert drafts.current(a, "s") == first

    # A change names the version it replaces; a stale writer is refused.
    changed = first | {"version": 2, "terms": fresh(60)["terms"]}
    second = drafts.save(a, "s", changed, first)
    assert second["version"] == 2 and drafts.current(a, "s")["version"] == 2
    with pytest.raises(Conflict):
        drafts.save(a, "s", first | {"version": 2}, first)
    with pytest.raises(Conflict):
        drafts.save(b, "s", second | {"version": 3}, second)

    # Only this exact version starts, and only once.
    assert not drafts.start(a, first)
    assert not drafts.start(b, second)
    assert drafts.start(a, second) and not drafts.start(a, second)
    assert drafts.current(a, "s")["state"] == "started"
    # Work that failed to start reopens it; linked work never does.
    drafts.reopen(a, second["id"])
    assert drafts.current(a, "s")["state"] == "open"
    assert drafts.start(a, second)
    work = uuid4()
    drafts.link(a, second["id"], work)
    drafts.reopen(a, second["id"])
    stored = drafts.current(a, "s")
    assert stored["state"] == "started" and stored["work_id"] == str(work)


def test_a_new_draft_supersedes_the_open_one(clients):
    a, _ = owners(clients)
    first = drafts.save(a, "s", fresh(), None)
    replaced = drafts.save(a, "s", fresh(90), first)
    assert replaced["id"] != first["id"] and drafts.current(a, "s") == replaced
    # Starting the replaced version is impossible; so is a second open draft.
    assert not drafts.start(a, first)
    with pytest.raises(Conflict):
        drafts.save(a, "s", fresh(14), first)
    with pytest.raises(Conflict):
        drafts.save(a, "s", fresh(14), None)
    assert drafts.current(a, "s") == replaced
