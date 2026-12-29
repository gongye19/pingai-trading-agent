"""Public workspace contract using only ASGI and disposable guest identities."""

import json
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from secrets import token_urlsafe
from threading import Barrier
from uuid import uuid4

import httpx2
import pytest
from eth_account import Account
from fastapi.testclient import TestClient

from app import worker
from app.conversation import agent, approvals
from app.experiments import ideas
from app.main import app
from tests.support.readings import from_idea, read
from tests.support.workspace import P, op, post, wait_for_job

ORIGIN = "https://web.example.test"
IP = "192.0.2.41"


@pytest.fixture
def public(clients, monkeypatch):
    # The clients fixture creates the schema in local mode before we switch modes.
    token = token_urlsafe(32)
    monkeypatch.setenv("GLM_PROFILE", "standard")
    monkeypatch.setenv("LLM_API_KEY", "fixture")
    monkeypatch.setenv("PINGAI_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("PINGAI_SERVICE_TOKEN", token)
    return {
        "origin": ORIGIN,
        "x-pingai": "workspace",
        "x-pingai-service": token,
        "x-pingai-client-ip": IP,
    }


def visitor(headers):
    # Emulate a private service hop. HTTPS here lets the test cookie jar model
    # the browser-facing connection even though no sockets are opened.
    return TestClient(
        app,
        headers=headers,
        base_url="https://api.example.test",
        client=("192.0.2.10", 443),
    )


def test_same_ip_visitors_keep_separate_sessions_across_refresh(public):
    with visitor(public) as a, visitor(public) as b:
        first = a.post(P + "identity")
        first.raise_for_status()
        cookie = SimpleCookie(first.headers["set-cookie"])["pingai_user"]
        assert cookie["secure"] and cookie["httponly"]
        assert cookie["samesite"].lower() == "strict"
        me = first.json()["id"]
        other = post(b, "identity")["id"]
        assert me != other
        chat = dict(id="s", title="Guest A", scope={"entry": "workspace"}, turns=[])
        post(a, "sessions", version=0, sessions=[chat], trials=[])
        assert post(a, "identity")["id"] == me
        assert a.get(P + "sessions").json()["sessions"] == [chat]
        assert not b.get(P + "sessions").json().get("sessions")
        assert b.get(P + "sessions", headers={"x-workspace-id": me}).status_code == 409
        post(a, "logout")
        assert a.get(P + "sessions").status_code == 401
        assert post(a, "identity")["id"] not in {me, other}
        assert not a.get(P + "sessions").json().get("sessions")
        assert post(b, "identity")["id"] == other


@pytest.mark.parametrize(
    "header,value",
    [
        ("x-pingai-service", None),
        ("x-pingai-service", "wrong-service"),
        ("x-pingai-client-ip", None),
        ("x-pingai-client-ip", "192.0.2.1, 192.0.2.2"),
        ("x-pingai-client-ip", "not-an-ip"),
        ("origin", None),
        ("origin", "https://other.example.test"),
        ("x-pingai", None),
    ],
)
def test_service_contract_applies_to_reads_and_writes(public, header, value):
    with visitor(public) as client:
        post(client, "identity")
        del client.headers[header]
        if value is not None:
            client.headers[header] = value
        assert client.get(P + "sessions").status_code == 403
        assert client.post(P + "identity").status_code == 403


def test_railway_missing_configuration_never_falls_back_to_local(clients, monkeypatch):
    a, _ = clients
    assert a.get(P + "sessions").status_code == 200
    with monkeypatch.context() as env:
        env.setenv("RAILWAY_ENVIRONMENT_ID", "qa-fixture")
        env.delenv("PINGAI_PUBLIC_ORIGIN", raising=False)
        env.delenv("PINGAI_SERVICE_TOKEN", raising=False)
        assert a.get(P + "sessions").status_code == 503
        assert a.post(P + "identity").status_code == 503
    assert a.get(P + "sessions").status_code == 200


@pytest.mark.parametrize("token", ["", "short"])
def test_incomplete_public_configuration_is_unavailable(public, monkeypatch, token):
    with visitor(public) as client:
        # Start with a valid service, then verify the per-request check.
        monkeypatch.setenv("PINGAI_SERVICE_TOKEN", token)
        assert client.post(P + "identity").status_code == 503


@pytest.fixture
def pending_tools():
    return []


@pytest.fixture
def upstream(monkeypatch, pending_tools):
    """Count model requests below the chat and worker code, without a provider."""
    calls = []

    def reply(request):
        calls.append(request.method)
        message = dict(role="assistant", content="Which period?")
        if pending_tools:
            name, params = pending_tools.pop(0)
            message = dict(
                role="assistant",
                tool_calls=[
                    dict(
                        id="fixture-call",
                        type="function",
                        function=dict(name=name, arguments=json.dumps(params)),
                    )
                ],
            )
        return httpx2.Response(
            200,
            json={
                "id": "fixture",
                "created": 1,
                "model": "glm-5.4",
                "object": "chat.completion",
                "choices": [
                    dict(
                        index=0,
                        message=message,
                        finish_reason="tool_calls"
                        if "tool_calls" in message
                        else "stop",
                    )
                ],
            },
        )

    transport = httpx2.AsyncClient(transport=httpx2.MockTransport(reply))
    build = agent.glm
    monkeypatch.setattr(
        agent, "config", lambda: ("glm-5.4", "fixture", "https://model.invalid")
    )
    monkeypatch.setattr(
        agent, "glm", lambda name, key, url: build(name, key, url, transport)
    )
    agent.assistant.cache_clear()
    ideas.checker.cache_clear()
    try:
        yield calls
    finally:
        agent.assistant.cache_clear()
        ideas.checker.cache_clear()


def ask(client):
    return client.post(P + "chat", json=dict(session_id="s", question="Compare BTC"))


@pytest.mark.parametrize("scope", ["USER", "IP", "SITE"])
def test_one_request_budget_survives_refresh(public, upstream, monkeypatch, scope):
    monkeypatch.setenv(f"PINGAI_{scope}_DAILY_REQUESTS", "1")
    other_ip = public | {"x-pingai-client-ip": "2001:db8::17"}
    with visitor(public) as a, visitor(public) as b, visitor(other_ip) as c:
        me = post(a, "identity")["id"]
        post(b, "identity")
        post(c, "identity")
        assert ask(a).status_code == 200 and len(upstream) == 1
        assert post(a, "identity")["id"] == me
        assert ask(a).status_code == 429 and len(upstream) == 1
        assert a.get(P + "sessions").status_code == 200
        assert ask(b).status_code == (200 if scope == "USER" else 429)
        assert ask(c).status_code == (429 if scope == "SITE" else 200)
        assert len(upstream) == {"USER": 3, "IP": 2, "SITE": 1}[scope]


@pytest.mark.parametrize("scope", ["USER", "IP", "SITE"])
def test_zero_budget_keeps_history_readable(public, upstream, monkeypatch, scope):
    monkeypatch.setenv(f"PINGAI_{scope}_DAILY_REQUESTS", "0")
    with visitor(public) as a:
        post(a, "identity")
        assert ask(a).status_code == 429
        assert a.get(P + "sessions").status_code == 200
        assert not upstream


def test_worker_observes_site_budget_consumed_by_chat(
    public, upstream, monkeypatch, pending_tools
):
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "3")
    with visitor(public) as a, visitor(public) as b:
        post(a, "identity")
        post(b, "identity")
        idea = dict(
            title="BTC",
            hypothesis="BTC rose",
            symbols=["BTC"],
            method="Total return",
            days=14,
        )
        # Two provider calls for the tool and answer, one in another workspace.
        pending_tools.append(("validate_idea", dict(idea=idea)))
        read(monkeypatch, from_idea("Check BTC over 14 days", idea))
        reply = post(b, "chat", session_id="idea", question="Check BTC over 14 days")
        (row,) = reply["actions"]
        assert len(upstream) == 2
        assert ask(a).status_code == 200 and len(upstream) == 3
        wait_for_job(lambda: worker.once(True))
        assert len(upstream) == 3
        (job,) = op(b)["items"]
        assert job["id"] == row["id"] and job["state"] == "failed"
        assert "Daily AI request" in str(job)
        assert not op(a)["items"]


def test_two_visitors_share_the_final_site_request(public, upstream, monkeypatch):
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "1")
    gate = Barrier(2)

    def chat(client):
        gate.wait(timeout=5)
        return ask(client).status_code

    with visitor(public) as a, visitor(public) as b:
        post(a, "identity")
        post(b, "identity")
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(chat, [a, b])) == [200, 429]
        assert len(upstream) == 1


@pytest.mark.parametrize("prior", ["stopped", "unknown-approval"])
def test_refused_turn_does_not_consume_model_budget(
    public, upstream, monkeypatch, prior
):
    monkeypatch.setenv("PINGAI_USER_DAILY_REQUESTS", "1")
    with visitor(public) as a:
        post(a, "identity")
        if prior == "stopped":
            token = dict(request_id=str(uuid4()), session_id="cancelled")
            post(a, "chat/stop", **token)
            refused = a.post(P + "chat", json=dict(question="Late question", **token))
            assert refused.status_code == 409
        else:
            decision = dict(run=str(uuid4()), approve=False)
            assert a.post(P + "chat/approve", json=decision).status_code == 404
        assert not upstream
        assert ask(a).status_code == 200 and len(upstream) == 1
        assert ask(a).status_code == 429 and len(upstream) == 1


@pytest.mark.parametrize("expired", [False, True])
def test_exhausted_guest_review_decisions(
    public, upstream, pending_tools, exchange, monkeypatch, expired
):
    if expired:
        monkeypatch.setattr(approvals, "MINUTES", 0)
    monkeypatch.setenv("PINGAI_USER_DAILY_REQUESTS", "1")
    address, cfg, _, submitted = exchange
    cfg["agentKey"] = Account.create().key
    order = dict(kind="order", symbol="ETH", side="buy", usd=20)
    pending_tools.append(("prepare_action", {"action": order}))
    with visitor(public) as a:
        post(a, "identity")
        post(a, "wallet", address=address)
        reply = post(a, "chat", session_id="s", question="Buy $20 of ETH now")
        review = reply["approval"]
        assert review and len(upstream) == 1 and not submitted
        for choice in (True, False):
            missing = dict(run=str(uuid4()), approve=choice)
            assert a.post(P + "chat/approve", json=missing).status_code == 404
        if expired:
            for choice in (True, False):
                old = dict(run=review["run"], approve=choice)
                response = a.post(P + "chat/approve", json=old)
                assert (
                    response.status_code == 409
                    and "expired" in response.json()["detail"]
                )
            assert len(upstream) == 1 and not submitted
            return
        decision = dict(run=review["run"], approve=True)
        assert a.post(P + "chat/approve", json=decision).status_code == 429
        assert op(a)["trades"][0]["state"] == "review" and not submitted
        decision["approve"] = False
        denied = post(a, "chat/approve", **decision)
        assert not denied["approval"]
        (trade,) = op(a)["trades"]
        assert trade["state"] == "rejected" and trade["id"] == review["id"]
        assert len(upstream) == 1 and not submitted
