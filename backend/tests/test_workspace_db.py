"""Opt-in, real Postgres tests in a per-run schema. No provider requests."""

import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app import agent, database
from app.contracts import Reply
from app.main import app

prefix = "/api/v1/research/"
headers = {"x-pingai": "workspace"}


@pytest.fixture
def clients(monkeypatch):
    if not os.getenv("PINGAI_TEST_DB"):
        pytest.skip("Run make db-test against local Postgres")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    original = database.url()
    assert original and "@127.0.0.1:55437/pingai" in original
    schema = "test_" + uuid4().hex
    with psycopg.connect(original, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv(
                "DATABASE_URL",
                make_conninfo(original, options=f"-csearch_path={schema},public"),
            )
            database.migrate()
            database.migrate()
            with (
                TestClient(app, headers=headers) as a,
                TestClient(app, headers=headers) as b,
            ):
                assert (
                    a.post(prefix + "identity").json()["id"]
                    != b.post(prefix + "identity").json()["id"]
                )
                yield a, b
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def memory(text="我习惯先看现金流"):
    return dict(id=str(uuid4()), kind="preference", body=text, version=0)


def test_recall_isolation_update_pause_delete_and_conflicts(clients, monkeypatch):
    a, b = clients
    m = memory()
    url = prefix + "memories"
    item = url + "/" + m["id"]
    assert a.post(url, json=m).json()["version"] == 1
    assert a.post(url, json=m).json()["version"] == 1
    assert b.get(item).status_code == 404
    assert b.post(url + "/search", json=dict(query="现金流")).json() == []
    assert b.post(url, json=m | dict(version=1, body="changed")).status_code == 404
    assert b.post(url + "/delete", json=dict(id=m["id"], version=1)).json() == {
        "deleted": False
    }
    assert (
        a.post(url, json=m | dict(version=1, body="关注毛利率")).json()["version"] == 2
    )
    assert a.post(url, json=m | dict(version=1, body="stale")).status_code == 409
    assert a.get(item).json()["revisions"][0]["body"] == m["body"]
    contexts = []

    async def fake(chat, context):
        contexts.append((context, chat.history))
        return Reply(answer="recorded")

    monkeypatch.setattr(agent, "ask", fake)
    monkeypatch.setattr(agent, "config", lambda: ("fake", "test", ""))
    query = dict(question="我的偏好", session_id="chat-a")
    reply = a.post(prefix + "chat", json=query).json()
    assert contexts[-1][0]["memories"][0]["body"] == "关注毛利率"
    assert b.post(prefix + "chat", json=query).json()["recall"] == []
    assert (
        a.post(url, json=m | dict(body="关注毛利率", version=2, enabled=False)).json()[
            "version"
        ]
        == 3
    )
    assert a.post(prefix + "chat", json=query).json()["recall"] == []
    turns = [
        dict(question="previous", answer="old", model="fake", recall=reply["recall"])
    ]
    s = dict(id="chat-a", title="workspace", scope=dict(entry="workspace"), turns=turns)
    a.post(
        prefix + "sessions", json=dict(version=0, sessions=[s], trials=[])
    ).raise_for_status()
    a.post(
        prefix + "chat", json=query | dict(history=[["previous", "old"]])
    ).raise_for_status()
    assert contexts[-1][1] == []
    assert a.post(url + "/delete", json=dict(id=m["id"], version=2)).status_code == 409
    assert a.post(url + "/delete", json=dict(id=m["id"], version=3)).json()["deleted"]
    assert a.get(item).status_code == 404
    with database.connect() as db:
        assert not db.execute("SELECT 1 FROM memory_revisions").fetchone()


def test_account_recovery_and_optimistic_locking(clients):
    a, b = clients
    body = dict(username="test-account", password=uuid4().hex)
    original = a.post(prefix + "identity").json()["id"]
    a.post(prefix + "register", json=body).raise_for_status()
    assert b.post(prefix + "register", json=body).status_code == 409
    s = dict(id="s", title="example", scope=dict(entry="workspace"), turns=[])
    data = dict(version=0, sessions=[s], trials=[])
    assert a.post(prefix + "sessions", json=data).json()["version"] == 1
    assert a.post(prefix + "sessions", json=data).json()["version"] == 1
    assert a.post(prefix + "sessions", json=data | dict(sessions=[])).status_code == 409
    assert not b.get(prefix + "sessions").json().get("sessions")
    assert (
        b.get(prefix + "sessions", headers={"x-workspace-id": original}).status_code
        == 409
    )
    a.post(prefix + "logout").raise_for_status()
    assert a.get(prefix + "sessions").status_code == 401
    assert (
        b.post(prefix + "login", json=body | dict(password="wrong-value")).status_code
        == 401
    )
    b.post(prefix + "login", json=body).raise_for_status()
    assert b.get(prefix + "sessions").json()["sessions"] == [s]


def test_semantic_lookup_without_literal_overlap(clients):
    a, _ = clients
    m = memory("我不喜欢在股价快速上涨后追高买入。") | dict(kind="lesson")
    a.post(prefix + "memories", json=m).raise_for_status()
    rows = a.post(prefix + "memories/search", json={"query": "不想追涨"}).json()
    assert rows[0]["id"] == m["id"]
    assert a.post(prefix + "memories/search", json={"query": "GOOGL"}).json() == []


def test_server_assembles_only_active_owner_and_chat(clients, monkeypatch):
    a, b = clients
    turns = [
        dict(model="glm", question=f"question {i}", answer=f"answer {i}")
        for i in range(10)
    ]
    turns[1]["question"] = "GOOGL margin explanation"
    s = dict(id="current", title="A", scope=dict(entry="workspace"), turns=turns)
    other = dict(
        id="other",
        title="B",
        scope=dict(entry="workspace"),
        turns=[dict(model="glm", question="private", answer="private")],
    )
    state = dict(version=0, sessions=[s, other], trials=[])
    bad = dict(s, scope=dict(entry="notebook"))
    assert (
        a.post(prefix + "sessions", json=dict(state, sessions=[bad])).status_code == 422
    )
    assert a.post(prefix + "sessions", json=state).json()["version"] == 1
    assert (
        a.post(prefix + "sessions", json=dict(state, version=1)).json()["version"] == 1
    )
    captured = []

    async def fake(chat, context):
        captured.append((chat.history, context))
        return Reply(answer="ok")

    monkeypatch.setattr(agent, "ask", fake)
    monkeypatch.setattr(agent, "config", lambda: ("test", "test", ""))
    q = {"session_id": "current", "question": "GOOGL margin"}
    a.post(prefix + "chat", json=q).raise_for_status()
    history, context = captured[-1]
    assert len(history) == 6 and history[0][0] == "question 4"
    assert "GOOGL margin explanation" in str(context)
    assert len(context["earlier"]) == 1
    assert "private" not in str(captured[-1])
    b.post(prefix + "chat", json=q).raise_for_status()
    assert not captured[-1][0] and "earlier" not in captured[-1][1]
