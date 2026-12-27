"""Public workspace contract using only ASGI and disposable guest identities."""

from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from secrets import token_urlsafe
from threading import Barrier

import httpx2
import pytest
from fastapi.testclient import TestClient

from app import worker
from app.automation import work
from app.conversation import agent
from app.experiments import ideas
from app.main import app
from tests.support.workspace import P, op, post, wait_for_job

ORIGIN = "https://web.example.test"
IP = "192.0.2.41"


@pytest.fixture
def public(clients, monkeypatch):
    # The clients fixture creates the schema in local mode before we switch modes.
    token = token_urlsafe(32)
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
    monkeypatch.setenv("PINGAI_SERVICE_TOKEN", token)
    with visitor(public) as client:
        assert client.post(P + "identity").status_code == 503


@pytest.fixture
def upstream(monkeypatch):
    """Count model requests below the chat and worker code, without a provider."""
    calls = []

    def reply(request):
        calls.append(request.method)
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
                        message=dict(role="assistant", content="Which period?"),
                        finish_reason="stop",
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


def test_worker_observes_site_budget_consumed_by_chat(public, upstream, monkeypatch):
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "1")
    with visitor(public) as a, visitor(public) as b:
        post(a, "identity")
        owner = post(b, "identity")["id"]
        idea = dict(
            title="BTC",
            hypothesis="BTC rose",
            symbols=["BTC"],
            method="Total return",
            days=14,
        )
        row, started = work.start_idea(owner, idea, "idea")
        assert started and ask(a).status_code == 200 and len(upstream) == 1
        wait_for_job(lambda: worker.once(True))
        assert len(upstream) == 1
        (job,) = op(b)["items"]
        assert job["id"] == str(row["id"]) and job["state"] != "completed"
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
