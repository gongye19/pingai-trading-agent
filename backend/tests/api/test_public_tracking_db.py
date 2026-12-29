"""A conditional-order clarification is a model turn under the daily limits."""

from datetime import timedelta

from fastapi.testclient import TestClient

from app import database
from app import public_access as access
from app.conversation import agent
from app.main import app
from tests.api.test_public import HEADERS, configure
from tests.support.models import call
from tests.support.nvda import READINGS
from tests.support.readings import by_question
from tests.support.workspace import P, model, op, post

QUESTION = "英伟达到200就买一张合约 五倍杠杆"


def usage(group):
    with database.connect() as db:
        rows = db.execute(
            "SELECT used FROM public_usage WHERE bucket LIKE %s ORDER BY bucket",
            (group + ":%",),
        ).fetchall()
    return [row["used"] for row in rows]


def test_clarification_spends_one_daily_model_credit(clients, monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "fixture", ""))
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as web:
        web.post(P + "identity").raise_for_status()
        # The interpreter reads the order's terms; the server asks for the rest.
        by_question(monkeypatch, READINGS)
        asks = call("ask_details", intent="conditional_order", side="buy")
        seen = model(monkeypatch, asks, "answered")
        reply = post(web, "chat", session_id="nvda", question=QUESTION)
        assert reply["answer"].startswith("请确认这笔条件单")
        assert not reply["approval"] and not reply["actions"] and len(seen) == 1
        assert usage("glm") == [1, 1, 1] and usage("chat") == [1]
        assert not op(web)["items"]

        # A full daily budget refuses the next request before any reply.
        monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "1")
        res = web.post(P + "chat", json=dict(session_id="nvda", question=QUESTION))
        assert res.status_code == 429
        assert usage("glm") == [1, 1, 1] and len(seen) == 1


def test_refund_returns_only_the_day_that_paid(clients):
    owner, network = "owner", "net"
    with database.connect() as db:
        today = db.execute("SELECT date_trunc('day', now(), 'UTC') AS d").fetchone()
        for scope in ("site", network, "user:" + owner):
            db.execute(
                "INSERT INTO public_usage(bucket,window_start,used) VALUES (%s,%s,2)",
                ("glm:" + scope, today["d"]),
            )
    # A unit prepaid before 00:00 UTC never reduces the new day's count.
    access.refund(owner, network, today["d"] - timedelta(days=1))
    assert usage("glm") == [2, 2, 2]
    access.refund(owner, network, today["d"])
    assert usage("glm") == [1, 1, 1]
    access.refund(owner, network, today["d"])
    assert usage("glm") == []
