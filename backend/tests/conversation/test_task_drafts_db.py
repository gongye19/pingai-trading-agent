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


def built_before(name, tmp_path, monkeypatch):
    """The test schema is built with the migrations before `name` only; the real
    migrate is returned for the upgrade. Requested before clients, which builds it."""
    from app import database

    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in (database.ROOT / "migrations").glob("*.sql"):
        if path.name < name:
            (migrations / path.name).symlink_to(path)
    migrate = database.migrate

    def upgrade_partly():
        with monkeypatch.context() as root:
            root.setattr(database, "ROOT", tmp_path)
            migrate()

    monkeypatch.setattr(database, "migrate", upgrade_partly)
    return migrate


@pytest.fixture
def at_ten(tmp_path, monkeypatch):
    return built_before("011", tmp_path, monkeypatch)


@pytest.fixture
def at_eleven(tmp_path, monkeypatch):
    return built_before("012", tmp_path, monkeypatch)


def test_upgrade_to_012_keeps_old_drafts_and_admits_searches(at_eleven, clients):
    import psycopg

    a, _ = owners(clients)
    idea = drafts.save(a, "old", fresh(), None)
    order = drafts.save(
        a, "order", task_state.fresh("tracking", "ETH 到 2000 就买"), None
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        drafts.save(a, "news", task_state.fresh("news", "每小时找 ETH 新闻"), None)
    at_eleven()
    at_eleven()  # Applied once.
    assert drafts.current(a, "old") == idea and drafts.current(a, "order") == order
    news = drafts.save(a, "news", task_state.fresh("news", "每小时找 ETH 新闻"), None)
    assert news["kind"] == "news"
    with pytest.raises(psycopg.errors.CheckViolation):
        drafts.save(a, "bad", task_state.fresh("trade", "x"), None)


def test_upgrade_to_011_keeps_old_drafts_and_admits_alerts(at_ten, clients):
    import psycopg

    a, _ = owners(clients)
    idea = drafts.save(a, "old", fresh(), None)
    strategy = task_state.fresh("strategy", "测试策略", fresh()["terms"])
    started = drafts.save(a, "ran", strategy, None)
    assert drafts.start(a, started)
    with pytest.raises(psycopg.errors.CheckViolation):
        drafts.save(a, "new", task_state.fresh("tracking", "ETH"), None)
    at_ten()
    at_ten()  # Applied once.
    assert drafts.current(a, "old") == idea
    assert drafts.current(a, "ran") == started | {"state": "started"}
    order = drafts.save(
        a, "new", task_state.fresh("tracking", "ETH 到 2000 就买"), None
    )
    alert = drafts.save(
        a, "note", task_state.fresh("alert", "ETH 到 2000 提醒我"), None
    )
    assert (order["kind"], alert["kind"]) == ("tracking", "alert")
    with pytest.raises(psycopg.errors.CheckViolation):
        drafts.save(a, "bad", task_state.fresh("trade", "x"), None)


def test_a_decided_or_passed_order_is_not_carried_on(clients):
    a, _ = owners(clients)
    order = drafts.save(a, "s", task_state.fresh("tracking", "ETH 到 2000 就买"), None)
    assert drafts.start(a, order)
    card = uuid4()
    drafts.link(a, order["id"], card)
    drafts.retire_work(a, uuid4())  # Another card: no change.
    assert drafts.current(a, "s")["state"] == "started"
    drafts.retire_work(a, card)
    assert drafts.current(a, "s") is None
    # Backtests and ideas keep their started draft for a follow-up change.
    idea = drafts.save(a, "i", fresh(), None)
    assert drafts.start(a, idea)
    drafts.link(a, idea["id"], card)
    drafts.retire_work(a, card)
    drafts.retire(a, idea["id"])
    assert drafts.current(a, "i")["state"] == "started"
