"""Another API Wallet for the same account needs its own trade reviews."""

from base64 import b64encode
from secrets import token_bytes
from time import time

import httpx
import pytest
from eth_account import Account

from app import worker
from app.automation import signals
from app.execution import testnet
from app.market import hyperliquid
from tests.support.http import stream
from tests.support.models import returns
from tests.support.proposals import proposal
from tests.support.readings import from_action, read
from tests.support.streaming import streamed
from tests.support.workspace import P, command, model, op, post, prepare, wait_for_job

AGENT = "wallet/agent"
CREDENTIALS = testnet.credentials


@pytest.fixture
def authorize(clients, exchange, monkeypatch):
    """Keep SDK transport fake, but resolve the actual guest authorization."""
    a, _ = clients
    master = Account.create()
    address = master.address.lower()
    monkeypatch.setenv("PINGAI_AGENT_KEY", b64encode(token_bytes(32)).decode())
    monkeypatch.setattr(testnet, "credentials", CREDENTIALS)
    post(a, "wallet", address=address)
    read = hyperliquid.info
    grants = []

    def info(kind, **params):
        if kind == "userRole":
            return dict(role="agent", data={"user": address})
        if kind == "extraAgents":
            return grants
        return read(kind, **params)

    def approve(url, *, json, **kwargs):
        action = json["action"]
        assert action["type"] == "approveAgent"
        assert action["hyperliquidChain"] == "Testnet"
        # Both authorizations remain valid at the venue. Only the local
        # disable and the new review identity distinguish them.
        grants.append(
            dict(
                address=action["agentAddress"],
                name=action["agentName"],
                validUntil=int(time() * 1000) + 86400000,
            )
        )
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"status": "ok"}
        )

    monkeypatch.setattr(hyperliquid, "info", info)
    monkeypatch.setattr(httpx, "post", approve)

    def grant():
        offer = post(a, AGENT + "/prepare", address=address)
        signature = master.sign_typed_data(full_message=offer["typedData"]).signature
        state = post(
            a,
            AGENT + "/confirm",
            id=offer["id"],
            signature="0x" + bytes(signature).hex(),
        )
        assert state["state"] == "active"
        assert state["id"] == offer["id"] == op(a)["agentId"]
        return offer["id"]

    return grant


def review(client, kind):
    params = dict(kind=kind, symbol="ETH", side="buy", usd=20)
    if kind == "alert":
        params.update(direction="above", threshold=100, lasts="24h")
    if kind == "strategy":
        params = proposal(client, "ETH") | {"executionMode": "testnet"}
    return post(client, "prepare", **params)


@pytest.mark.parametrize(
    "kind,action",
    [
        ("order", "confirm"),
        ("alert", "start"),
        ("alert", "resume"),
        ("alert", "run"),
        ("strategy", "start"),
        ("strategy", "resume"),
        ("strategy", "run"),
    ],
)
def test_old_review_does_not_transfer(clients, exchange, authorize, kind, action):
    a, _ = clients
    original = authorize()
    card = review(a, kind)
    assert card["spec"]["agentId"] == original
    if action in ("resume", "run"):
        card = command(a, card)
    if action == "resume":
        card = command(a, card, "pause")

    if action == "confirm":
        path = P + "trade"
        body = dict(id=card["id"], operation=action)
    else:
        path = P + "command"
        body = dict(id=card["id"], revision=card["revision"], action=action)

    post(a, AGENT + "/disable", id=original)
    disabled = op(a)
    assert disabled["agentId"] is None and not disabled["signing"]
    assert a.post(path, json=body).status_code == 403 and not exchange[-1]
    current = authorize()
    assert current != original
    assert a.post(path, json=body).status_code == 409 and not exchange[-1]
    assert op(a)["agentId"] == current
    if kind == "order":
        fresh = review(a, kind)
        assert fresh["state"] == "review" and fresh["spec"]["agentId"] == current
    else:
        assert command(a, card, "cancel")["state"] == "cancelled"


def test_worker_must_not_send_old_alert_with_new_grant(
    clients, exchange, authorize, monkeypatch
):
    a, _ = clients
    first = authorize()
    alert = command(a, review(a, "alert"))
    assert alert["state"] == "active" and alert["spec"]["agentId"] == first
    post(a, AGENT + "/disable", id=first)
    assert authorize() != first
    monkeypatch.setattr(signals, "quote", lambda _: ("2000", "fixture"))
    wait_for_job(worker.once)
    assert not exchange[-1]
    snapshot = op(a)
    assert not snapshot["trades"]
    assert (
        next(t for t in snapshot["items"] if t["id"] == alert["id"])["state"]
        == "completed"
    )


@pytest.mark.parametrize("conditional", [False, True])
def test_chat_cannot_confirm_an_earlier_grant(
    clients, exchange, authorize, monkeypatch, conditional
):
    a, _ = clients
    first = authorize()
    order = dict(kind="order", symbol="ETH", side="buy", usd=20)
    question = "现在买入20美元ETH"
    if conditional:
        order.update(kind="alert", direction="below", threshold=1900, lasts="today")
        question = "今天ETH跌到1900买入20美元ETH"
        read(monkeypatch, from_action(question, order))
    seen = model(monkeypatch, prepare(**order), "Review again.")
    reply = post(a, "chat", session_id="one", question=question)
    (card,) = reply["actions"]
    assert card["spec"]["agentId"] == first and not exchange[-1]
    post(a, AGENT + "/disable", id=first)
    assert authorize() != first
    decision = dict(run=reply["approval"]["run"], approve=True)
    calls_before = len(seen)
    result = post(a, "chat/approve", **decision)
    if conditional:
        assert "监控未启动" in result["answer"]
        assert not result["approval"] and not result["actions"]
    else:
        assert returns(seen)[-1]["error"] == "conflict"
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    assert not exchange[-1]
    state = op(a)
    if conditional:
        assert len(seen) == calls_before
        (draft,) = state["items"]
        assert draft["id"] == card["id"] and draft["state"] == "draft"
        assert (
            draft["revision"] == card["revision"] and draft["spec"]["agentId"] == first
        )
        assert not state["trades"]
    assert not any(item["state"] == "active" for item in state["items"])
    assert all(t["state"] == "review" for t in state["trades"])


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
def test_current_grant_starts_alert_without_model_continuation(
    clients, exchange, authorize, monkeypatch, ndjson
):
    a, _ = clients
    grant = authorize()
    terms = dict(
        kind="alert",
        symbol="ETH",
        direction="below",
        threshold=1900,
        side="buy",
        usd=20,
        lasts="24h",
    )
    question = "24小时内ETH跌到1900买入20美元ETH"
    read(monkeypatch, from_action(question, terms))
    seen = model(monkeypatch, prepare(**terms), "Unexpected continuation")
    reply = post(a, "chat", session_id="one", question=question)
    (card,) = reply["actions"]
    assert card["state"] == "draft" and card["spec"]["agentId"] == grant
    assert len(seen) == 1
    decision = dict(run=reply["approval"]["run"], approve=True)
    if ndjson:
        resumed = streamed(monkeypatch, ["Unexpected continuation"])
        *_, done = stream(a, "chat/approve", **decision)
        assert not resumed and done["type"] == "done"
        result = done["reply"]
    else:
        result = post(a, "chat/approve", **decision)
    assert len(seen) == 1
    assert not result["approval"] and not result["actions"]
    state = op(a)
    (active,) = state["items"]
    assert active["id"] == card["id"] and active["state"] == "active"
    assert not state["trades"] and not exchange[-1]
