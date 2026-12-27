"""An old guest may still have a session with inactive or hidden trading records."""

import json
from uuid import UUID

import pytest

from app import database
from app.automation import work
from tests.api.test_public import HEADERS, configure
from tests.support.workspace import P, command, model, op, post


@pytest.fixture
def old_session(clients, signed_exchange, monkeypatch):
    a, _ = clients
    owner = UUID(post(a, "identity")["id"])
    rule = dict(kind="alert", symbol="ETH", direction="above", threshold=2100)
    card = command(a, post(a, "prepare", **rule, side="buy", usd=20, lasts="24h"))
    plain = command(a, post(a, "prepare", **rule))
    with database.connect() as db:
        for item, title in [(card, "old order"), (plain, "visible reminder")]:
            db.execute(
                "UPDATE work_items SET session_id='prior' WHERE id=%s", (item["id"],)
            )
            work.event(db, owner, UUID(item["id"]), "alert", title, notification={})
    configure(monkeypatch)
    a.headers.update(HEADERS)
    monkeypatch.setenv("RAILWAY_TEST_MODE", "")
    yield a, card, plain
    assert not signed_exchange[-1]


@pytest.mark.parametrize("same_chat", [True, False], ids=["ordinary", "control"])
def test_hidden_tracking_stays_out_of_model_input(old_session, monkeypatch, same_chat):
    a, card, plain = old_session
    seen = model(monkeypatch, "只查看任务。")
    reply = post(
        a,
        "chat",
        session_id="prior" if same_chat else "other",
        question="你好" if same_chat else "恢复全部tracking",
    )
    assert not reply["actions"] and not reply["approval"]
    assert "匹配到 1 条 Tracking" not in reply["answer"]
    if same_chat:
        assert seen and plain["id"] in seen[0][0].parts[0].content
    for messages in seen:
        context = json.loads(messages[0].parts[0].content)["context"]
        assert card["id"] not in str(context)


def test_old_preview_never_discloses_account(old_session):
    a, card, _ = old_session
    res = a.post(P + "prepare", json=dict(kind="pause", target=card["id"]))
    assert card["spec"]["account"] not in res.text
    assert not res.is_success or not res.json().get("spec", {}).get("side")


@pytest.mark.parametrize("single", [False, True], ids=["all", "one"])
def test_read_does_not_change_hidden_inbox(old_session, single):
    a, card, plain = old_session
    with database.connect() as db:
        hidden = db.execute(
            "SELECT id FROM work_events WHERE ref=%s AND notification IS NOT NULL",
            (card["id"],),
        ).fetchone()["id"]
    post(a, "read", **({"id": hidden} if single else {}))
    with database.connect() as db:
        rows = db.execute(
            "SELECT ref,unread FROM work_events WHERE notification IS NOT NULL"
        ).fetchall()
    flags = {str(row["ref"]): row["unread"] for row in rows}
    assert flags[card["id"]] and flags[plain["id"]] == single
    assert op(a)["unread"] == int(single)
