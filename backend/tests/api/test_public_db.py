"""Public API and worker use the same PostgreSQL counters, no provider traffic."""

import os
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx2
import pytest
from eth_account import Account
from fastapi.testclient import TestClient

from app import database, worker
from app import public_access as access
from app.conversation import agent, reads
from app.main import app
from tests.api.test_public import HEADERS, configure
from tests.conversation.test_chat_stream import sse
from tests.experiments.test_idea_dedupe_db import ask
from tests.support.http import stream
from tests.support.readings import from_action, read
from tests.support.workspace import P, model, op, post, prepare, wait_for_job


@pytest.fixture(params=["public", "railway-testnet"])
def web(clients, monkeypatch, request):
    if request.param == "railway-testnet":
        monkeypatch.setenv("RAILWAY_PROJECT_ID", "fixture")
        monkeypatch.setenv("PINGAI_WORKSPACE_MODE", "testnet")
        monkeypatch.setenv("PINGAI_AGENT_KEY", b64encode(os.urandom(32)).decode())
    configure(monkeypatch)
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "fixture", ""))
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as client:
        yield client


def test_guest_cookie_isolation_and_redaction(web):
    first = web.post(P + "identity")
    cookie = first.headers["set-cookie"].lower()
    assert all(
        part in cookie
        for part in ["secure", "httponly", "samesite=strict", "path=/api"]
    )
    assert web.post(P + "identity").json() == first.json()
    bad = web.post(P + "register", json={"username": "bad!", "password": "private"})
    assert bad.status_code == 422 and "private" not in bad.text
    web.cookies.clear()
    assert web.get(P + "sessions").status_code == 401
    second = web.post(P + "identity")
    assert first.json()["id"] != second.json()["id"]
    assert (
        web.get(
            P + "sessions", headers={"x-workspace-id": first.json()["id"]}
        ).status_code
        == 409
    )


def test_network_identity_cap_and_expiry(web, monkeypatch):
    monkeypatch.setitem(access.LIMITS, "identity", (1, 4))
    assert web.post(P + "identity").status_code == 200
    web.cookies.clear()
    assert web.post(P + "identity").status_code == 429
    assert (
        web.post(
            P + "identity", headers={"x-pingai-client-ip": "192.0.2.2"}
        ).status_code
        == 200
    )
    with database.connect() as db:
        db.execute("UPDATE public_usage SET window_start=now()-interval '2 minutes'")
    assert web.post(P + "identity").status_code == 200


def test_daily_budget_prevents_steering_and_approval_preserves_reads(web, monkeypatch):
    seen = model(monkeypatch, "fixture")
    monkeypatch.setenv("PINGAI_USER_DAILY_REQUESTS", "1")
    monkeypatch.setenv("PINGAI_IP_DAILY_REQUESTS", "2")
    web.post(P + "identity").raise_for_status()
    body = {"question": "test", "session_id": "first"}
    web.post(P + "chat", json=body).raise_for_status()
    assert (
        web.post(
            P + "chat", json=body | dict(session_id="next", prior_questions=["one"])
        ).status_code
        == 429
    )
    assert (
        web.post(
            P + "chat/approve", json=dict(run=str(uuid4()), approve=True)
        ).status_code
        == 404
    )
    assert web.get(P + "sessions").status_code == 200
    web.post(
        P + "chat/stop", json=dict(session_id="s", request_id=str(uuid4()))
    ).raise_for_status()
    for expected in [200, 429]:
        web.cookies.clear()
        web.post(P + "identity").raise_for_status()
        assert web.post(P + "chat", json=body).status_code == expected
    assert len(seen) == 2


def test_competing_daily_requests_are_atomic(web, monkeypatch):
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "1")
    gate = Barrier(5)

    def reserve(n):
        gate.wait()
        try:
            access.model_unit(uuid4(), str(n))
        except access.Limit:
            return False
        return True

    with ThreadPoolExecutor(5) as pool:
        assert sum(pool.map(reserve, range(5))) == 1
    with database.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) AS n FROM public_usage WHERE bucket LIKE 'glm:%'"
            ).fetchone()["n"]
            == 3
        )
        db.execute("UPDATE public_usage SET window_start=now()-interval '1 day'")
    access.model_unit(uuid4(), "new")
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "0")
    with pytest.raises(access.Limit):
        access.model_unit(uuid4(), "new")


def test_streamed_followup_requires_another_unit(web, monkeypatch):
    monkeypatch.setenv("PINGAI_USER_DAILY_REQUESTS", "1")
    web.post(P + "identity").raise_for_status()
    sent = []

    def api(request):
        sent.append(1)
        return sse(
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "c",
                        "type": "function",
                        "function": {"name": "quote", "arguments": '{"symbol":"ETH"}'},
                    }
                ],
            },
            finish="tool_calls",
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(api))
    fixture = agent.glm("glm-5.4", "fake", "https://fixture.invalid", client)
    monkeypatch.setattr(
        agent, "assistant", lambda: agent.build(fixture, agent.settings("glm-5.4"))
    )
    monkeypatch.setattr(
        reads.tools,
        "quote",
        lambda symbol: dict(symbol=symbol, price=2000, source="fixture"),
    )
    events = stream(web, "chat", question="ETH?", session_id="s")
    assert events[-1]["type"] == "error" and events[-1]["status"] == 429
    assert len(sent) == 1


def test_worker_charged_to_original_network(web, monkeypatch):
    monkeypatch.setenv("PINGAI_IP_DAILY_REQUESTS", "1")
    web.post(P + "identity").raise_for_status()
    ask(web, monkeypatch)
    monkeypatch.setattr(worker.ideas, "run", lambda job: pytest.fail("Over quota"))
    wait_for_job(lambda: worker.once(True))
    (idea,) = op(web)["items"]
    assert idea["state"] == "failed"
    assert "Daily AI request" in str(idea)


@pytest.mark.parametrize("conditional", [False, True])
def test_quota_allows_only_owner_to_decline_once(
    web, exchange, monkeypatch, conditional
):
    address, cfg, _, submitted = exchange
    web.post(P + "identity").raise_for_status()
    post(web, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    action = dict(kind="order", symbol="ETH", side="buy", usd=20)
    question = "现在买入 20 美元 ETH"
    if conditional:
        action.update(kind="alert", direction="below", threshold=1900, lasts="today")
        question = "今天跌到1900买入20美元ETH"
        read(monkeypatch, from_action(question, action))
    seen = model(monkeypatch, prepare(**action), "unexpected model call")
    approval = post(web, "chat", question=question, session_id="s")["approval"]
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "0")
    route = P + "chat/approve"
    yes = dict(run=approval["run"], approve=True)
    no = dict(run=approval["run"], approve=False)
    assert web.post(route, json=yes).status_code == 429
    assert (
        web.post(P + "chat", json=dict(question="continue", session_id="s")).status_code
        == 429
    )
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as other:
        other.post(P + "identity").raise_for_status()
        assert other.post(route, json=no).status_code == 404
    *shown, done = stream(web, "chat/approve", **no)
    assert shown == [{"type": "delta", "text": "已拒绝该请求。"}]
    assert done["type"] == "done" and done["reply"]["answer"] == "已拒绝该请求。"
    assert not done["reply"]["approval"] and not done["reply"]["actions"]
    record = op(web)["items" if conditional else "trades"][0]
    assert record["state"] == ("cancelled" if conditional else "rejected")
    assert web.post(route, json=no).status_code == 409
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "10")
    assert web.post(route, json=yes).status_code == 409
    assert len(seen) == 1 and not submitted


def test_invalid_and_stopped_requests_do_not_spend_last_credit(web, monkeypatch):
    seen = model(monkeypatch, "ok")
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "1")
    web.post(P + "identity").raise_for_status()
    stopped = dict(request_id=str(uuid4()), session_id="late")
    post(web, "chat/stop", **stopped)
    assert web.post(P + "chat", json=stopped | dict(question="Late")).status_code == 409
    assert (
        web.post(
            P + "chat/approve", json=dict(run=str(uuid4()), approve=True)
        ).status_code
        == 404
    )
    assert not seen
    assert post(web, "chat", question="Normal")["answer"] == "ok"
    assert len(seen) == 1
    assert web.post(P + "chat", json={"question": "Again"}).status_code == 429


def test_expired_approval_and_one_authorized_activation(web, exchange, monkeypatch):
    address, cfg, _, submitted = exchange
    web.post(P + "identity").raise_for_status()
    post(web, "wallet", address=address)
    cfg["agentKey"] = Account.create().key
    terms = dict(
        kind="alert",
        symbol="ETH",
        side="buy",
        usd=20,
        direction="below",
        threshold=1900,
        lasts="today",
    )
    question = "今天跌到1900买入20美元ETH"
    # The last message ("next") reads as about no task.
    plain = dict(act="other")
    read(monkeypatch, from_action(question, terms), from_action(question, terms), plain)
    alert = prepare(**terms)
    seen = model(monkeypatch, alert, alert, "last credit")

    def model_usage():
        with database.connect() as db:
            rows = db.execute(
                "SELECT used FROM public_usage WHERE bucket LIKE 'glm:%'"
            ).fetchall()
        return [row["used"] for row in rows]

    def create(session):
        reply = post(web, "chat", question=question, session_id=session)
        approval = reply["approval"]
        return approval["id"], dict(run=approval["run"], approve=True)

    _, expired = create("one")
    target, valid = create("two")
    with database.connect() as db:
        db.execute(
            "UPDATE agent_runs SET expires=now()-interval '1 minute' WHERE id=%s",
            (expired["run"],),
        )
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "3")
    assert len(seen) == 2 and model_usage() == [2, 2, 2]
    assert web.post(P + "chat/approve", json=expired).status_code == 409
    assert model_usage() == [2, 2, 2]
    result = post(web, "chat/approve", **valid)
    assert "已启动一次性监控" in result["answer"]
    assert not result["approval"] and not result["actions"]
    assert web.post(P + "chat/approve", json=valid).status_code == 409
    state = op(web)
    assert [i["id"] for i in state["items"] if i["state"] == "active"] == [target]
    assert not state["trades"] and not submitted
    assert len(seen) == 2 and model_usage() == [2, 2, 2]
    # Only the next model request should spend the remaining daily unit.
    assert post(web, "chat", question="next")["answer"] == "last credit"
    assert model_usage() == [3, 3, 3]
    assert web.post(P + "chat", json=dict(question="extra")).status_code == 429
    assert len(seen) == 3 and not submitted


def test_wallet_and_tracking_are_scoped_to_the_verified_workspace(web, exchange):
    address, _, _, submitted = exchange
    owner = web.post(P + "identity").json()["id"]
    state = op(web)
    assert not state["researchOnly"] and not state["signing"] and not state["address"]
    post(web, "wallet", address=address)
    assert op(web)["address"].lower() == address.lower()
    assert not op(web)["signing"]
    if os.getenv("RAILWAY_PROJECT_ID"):
        assert web.get(P + "wallet/agent").json()["available"]
        draft = post(web, "wallet/agent/prepare", address=address)
        assert draft["typedData"]["domain"]["chainId"] == 421614
        assert draft["typedData"]["message"]["hyperliquidChain"] == "Testnet"
        assert not op(web)["signing"]
    web.cookies.clear()
    assert web.post(P + "identity").json()["id"] != owner
    assert (
        web.get(P + "operations", headers={"x-workspace-id": owner}).status_code == 409
    )
    assert op(web)["address"] is None and not op(web)["items"]
    assert not submitted
