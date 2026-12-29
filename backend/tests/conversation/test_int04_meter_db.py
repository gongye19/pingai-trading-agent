"""INT-04. Count actual adapter calls using a local HTTP transport and a fresh guest."""

import asyncio
import json
from threading import Event
from uuid import uuid4

import httpx
import pytest
from eth_account import Account
from fastapi.testclient import TestClient

from app import database
from app.conversation import agent, intent
from app.main import app
from tests.api.test_public import HEADERS, configure
from tests.support.workspace import P, op, post

interpreter = pytest.importorskip(
    "app.conversation.interpreter",
    reason="Requires INT-02",
    exc_type=ModuleNotFoundError,
)
if "market" not in interpreter.Terms.model_fields:
    pytest.skip("Requires the S3a interpreter", allow_module_level=True)

READ = interpreter.read
JUDGE = intent.judge
QUESTION = "Buy $25 of ETH if it falls to $1900 today."
ACTION = dict(
    kind="alert",
    symbol="ETH",
    side="buy",
    usd=25,
    direction="below",
    threshold=1900,
    lasts="today",
)
TERMS = dict(
    symbols=[dict(ticker="ETH", quote="ETH")],
    trade=dict(side="buy", quote="Buy"),
    trigger=dict(
        price=1900,
        direction="below",
        direction_quote="falls to",
        quote="falls to $1900",
    ),
    amount=dict(value=25, unit="usd", quote="$25"),
    lasts=dict(period="today", quote="today"),
)


def response(call, arguments):
    return dict(
        role="assistant",
        content=None,
        tool_calls=[
            dict(
                id="tool-" + call,
                type="function",
                function=dict(name=call, arguments=json.dumps(arguments)),
            )
        ],
    )


def counts():
    with database.connect() as db:
        return [
            r["used"]
            for r in db.execute(
                "SELECT used FROM public_usage WHERE bucket LIKE 'glm:%'"
            )
        ]


@pytest.mark.parametrize("cap", [0, 1, 2, 3])
def test_tracking_call_budget_and_replay(clients, exchange, monkeypatch, cap):
    """Both models, then the separate intent check. Never charge for replays."""
    calls = []
    attempted = Event()

    def respond(req):
        assert req.url.host == "fixture.invalid"
        body = json.loads(req.content)
        tools = [t["function"]["name"] for t in body.get("tools", [])]
        if "reading" in tools:
            calls.append("reading")
            message = response(
                "reading",
                dict(
                    act="new",
                    market="unstated",
                    task="tracking",
                    terms=json.dumps(TERMS),
                ),
            )
        elif "prepare_action" in tools and "propose" not in calls:
            calls.append("propose")
            message = response("prepare_action", dict(action=ACTION))
        elif not tools:
            calls.append("judge")
            message = dict(role="assistant", content="true")
        else:
            calls.append("followup")
            message = dict(role="assistant", content="Check the card.")
        attempted.set()
        finish = "tool_calls" if "tool_calls" in message else "stop"
        choice = dict(index=0, message=message, finish_reason=finish)
        return httpx.Response(
            200,
            json=dict(
                id="fake",
                object="chat.completion",
                created=1,
                model="glm-5.4",
                choices=[choice],
            ),
        )

    configure(monkeypatch)
    monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", str(cap))
    monkeypatch.setattr(interpreter, "read", READ)
    monkeypatch.setattr(intent, "judge", JUDGE)
    monkeypatch.setattr(
        agent, "config", lambda: ("glm-5.4", "fixture", "https://fixture.invalid/v4")
    )
    wire = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    glm = agent.glm
    monkeypatch.setattr(agent, "glm", lambda *args: glm(*args, wire))
    monkeypatch.setattr(
        agent,
        "assistant",
        lambda: agent.build(agent.glm(*agent.config()), agent.settings("glm-5.4")),
    )
    address, cfg, _, sent = exchange
    try:
        with TestClient(app, base_url="https://api.internal", headers=HEADERS) as a:
            post(a, "identity")
            post(a, "wallet", address=address)
            cfg["agentKey"] = Account.create().key
            body = dict(question=QUESTION, session_id="desk", request_id=str(uuid4()))
            first = a.post(P + "chat", json=body)
            # With just one credit, the parallel interpreter can still be in
            # flight when the main request is denied.
            if cap == 1:
                assert attempted.wait(3), (first.status_code, first.text)
            assert len(calls) == cap and len(set(calls)) == cap, calls
            expected = [cap] * 3 if cap else []
            assert counts() == expected
            assert a.post(P + "chat", json=body).status_code == 409
            if cap < 3:
                assert first.status_code == 429, (calls, first.text)
                assert not op(a)["items"]
            else:
                assert sorted(calls) == ["judge", "propose", "reading"]
                assert first.status_code == 200, first.text
                key = first.json()["approval"]["run"]
                decision = dict(run=key, approve=True)
                assert a.post(P + "chat/approve", json=decision).status_code == 429
                assert op(a)["items"][0]["state"] == "draft"
                monkeypatch.setenv("PINGAI_SITE_DAILY_REQUESTS", "4")
                post(a, "chat/approve", **decision)
                assert op(a)["items"][0]["state"] == "active"
                assert a.post(P + "chat/approve", json=decision).status_code == 409
            assert counts() == expected and len(calls) == cap and not sent
            assert not op(a)["trades"]
    finally:
        asyncio.run(wire.aclose())
