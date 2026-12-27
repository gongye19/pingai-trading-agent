"""An isolated guest challenge never grants another workspace signing rights."""

from base64 import b64encode
from datetime import UTC, datetime, timedelta
from secrets import token_bytes
from uuid import UUID, uuid4

import httpx
import pytest
from eth_account import Account
from hyperliquid.api import API

from app.market import hyperliquid
from tests.support.workspace import P, op, post

AGENT = "wallet/agent"
APPROVE = "HyperliquidTransaction:ApproveAgent"


@pytest.fixture
def guest(clients, monkeypatch):
    # Fresh, synthetic test identities. No browser extension or shared credentials.
    def unexpected(*args, **kwargs):
        pytest.fail("No exchange request expected for an unapproved challenge")

    monkeypatch.setattr(httpx.Client, "send", unexpected)
    monkeypatch.setattr(API, "post", unexpected)
    monkeypatch.setattr(hyperliquid, "info", unexpected)
    monkeypatch.setenv("PINGAI_AGENT_KEY", b64encode(token_bytes(32)).decode())
    a, b = clients
    account = Account.create()
    for client in (a, b):
        post(client, "wallet", address=account.address)
    return a, b, account


def status(client):
    res = client.get(P + AGENT)
    res.raise_for_status()
    return res.json()


def prepare(client, account):
    before = datetime.now(UTC)
    offer = post(client, AGENT + "/prepare", address=account.address)
    after = datetime.now(UTC)
    assert UUID(offer["id"])
    expiry = datetime.fromisoformat(offer["expiresAt"])
    assert expiry.utcoffset() == timedelta(0)
    assert before + timedelta(seconds=299) <= expiry <= after + timedelta(seconds=301)
    data = offer["typedData"]
    assert data["primaryType"] == APPROVE
    assert data["domain"]["chainId"] == 421614
    message = data["message"]
    assert message["hyperliquidChain"] == "Testnet"
    assert message["agentAddress"].lower() == offer["agentAddress"].lower()
    assert message["agentName"] and type(message["nonce"]) is int
    assert [f["name"] for f in data["types"][APPROVE]] == [
        "hyperliquidChain",
        "agentAddress",
        "agentName",
        "nonce",
    ]
    return offer


def confirm(client, offer, signer):
    signed = signer.sign_typed_data(full_message=offer["typedData"])
    body = {"id": offer["id"], "signature": "0x" + bytes(signed.signature).hex()}
    return client.post(P + AGENT + "/confirm", json=body)


def test_pending_challenge_is_private_and_cancellable(guest):
    a, b, account = guest
    initial = status(a)
    assert initial["available"] and not initial["manual"]
    assert initial["state"] == "disabled" and initial["id"] is None
    disable = P + AGENT + "/disable"
    assert a.post(disable, json={"id": str(uuid4())}).status_code == 409
    offer = prepare(a, account)
    pending = status(a)
    assert pending["state"] == "pending" and pending["id"] == offer["id"]
    assert status(b)["state"] == "disabled"
    assert confirm(b, offer, account).status_code == 404
    for body in ({}, {"id": "invalid"}):
        assert a.post(disable, json=body).status_code == 422
    assert a.post(disable, json={"id": str(uuid4())}).status_code == 409
    assert status(a)["state"] == "pending"
    for _ in range(2):
        disabled = post(a, AGENT + "/disable", id=offer["id"])
        assert disabled["state"] == "disabled" and disabled["id"] == offer["id"]
        assert disabled["agentAddress"] == pending["agentAddress"]
        assert disabled["agentName"] == pending["agentName"]
    assert confirm(a, offer, account).status_code == 409
    newer = prepare(a, account)
    assert newer["id"] != offer["id"]
    assert a.post(disable, json={"id": offer["id"]}).status_code == 409
    assert status(a)["id"] == newer["id"]
    assert confirm(a, offer, account).status_code == 404
    assert not op(a)["trades"] and not op(b)["trades"]


def test_wrong_signer_cannot_enable_a_guest(guest):
    a, _, account = guest
    offer = prepare(a, account)
    assert confirm(a, offer, Account.create()).status_code == 422
    assert status(a)["state"] != "active" and not op(a)["trades"]


def test_rebinding_invalidates_pending_authorization(guest):
    a, _, account = guest
    offer = prepare(a, account)
    other = Account.create()
    post(a, "wallet", address=other.address)
    assert confirm(a, offer, account).status_code == 404
    assert status(a)["state"] != "active"
    post(a, "wallet", address=account.address)
    assert confirm(a, offer, account).status_code == 404
    assert status(a)["state"] != "active"


def test_unconfigured_guest_can_bind_but_not_authorize(guest, monkeypatch):
    a, _, account = guest
    monkeypatch.setenv("PINGAI_AGENT_KEY", "")
    assert status(a)["available"] is False
    response = a.post(P + AGENT + "/prepare", json={"address": account.address})
    assert response.status_code == 503
    assert not op(a)["signing"]
