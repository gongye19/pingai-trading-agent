"""Ephemeral test identities and offline Testnet exchange, including SDK parity."""

import base64
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from eth_account import Account
from eth_account.messages import encode_defunct, encode_typed_data
from hyperliquid.utils.signing import sign_agent

from app.database import connect
from app.execution import agent_keys, testnet
from app.market import hyperliquid
from tests.support.workspace import P, op, post

BASE = "wallet/agent"
REAL = testnet.credentials


@pytest.fixture
def venue(clients, exchange, monkeypatch, tmp_path):
    a, b = clients
    _, _, data, orders = exchange
    master = Account.create()
    address = master.address.lower()
    calls = []
    env = SimpleNamespace(
        master=master,
        address=address,
        calls=calls,
        orders=orders,
        data=data,
        result="ok",
        grants=[],
        role="agent",
    )
    monkeypatch.setattr(agent_keys, "ROOT", tmp_path)
    monkeypatch.setattr(testnet, "credentials", REAL)
    monkeypatch.setenv("PINGAI_AGENT_KEY", base64.b64encode(os.urandom(32)).decode())
    ordinary = hyperliquid.info

    def info(kind, **params):
        if kind == "userRole":
            if env.role == "timeout":
                raise TimeoutError
            return {"role": env.role, "data": {"user": address}}
        if kind == "extraAgents":
            assert params == {"user": address}
            return env.grants
        return ordinary(kind, **params)

    def approve(url, *, json, timeout, follow_redirects):
        assert url == "https://api.hyperliquid-testnet.xyz/exchange"
        assert 0 < timeout <= 10 and not follow_redirects
        calls.append(json)
        action = json["action"]
        assert (
            action["type"] == "approveAgent" and action["hyperliquidChain"] == "Testnet"
        )
        assert (
            action["nonce"] == json["nonce"] and action["signatureChainId"] == "0x66eee"
        )
        # The wallet's EIP-712 signature must agree with the official SDK.
        assert sign_agent(master, dict(action), False) == json["signature"]
        if env.result == "timeout":
            raise httpx.ReadTimeout("not returned")
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"status": env.result}
        )

    monkeypatch.setattr(hyperliquid, "info", info)
    monkeypatch.setattr(httpx, "post", approve)
    for client in a, b:
        post(client, "wallet", address=master.address)
    return env


def prepare(client, venue):
    challenge = post(client, BASE + "/prepare", address=venue.address)
    typed = challenge["typedData"]
    assert typed["primaryType"] == "HyperliquidTransaction:ApproveAgent"
    assert typed["domain"]["chainId"] == 421614
    assert typed["message"]["agentAddress"] == challenge["agentAddress"]
    assert typed["message"]["hyperliquidChain"] == "Testnet"
    assert abs(typed["message"]["nonce"] - time.time() * 1000) < 5000
    assert challenge["expiresAt"].endswith("Z")
    venue.grants.append(
        dict(
            address=challenge["agentAddress"],
            name=typed["message"]["agentName"],
            validUntil=int(time.time() * 1000) + 86400000,
        )
    )
    signature = venue.master.sign_message(encode_typed_data(full_message=typed))
    return dict(id=challenge["id"], signature="0x" + signature.signature.hex())


def stored():
    with connect() as db:
        return db.execute("SELECT * FROM testnet_agents").fetchone()


def status(client):
    response = client.get(P + BASE)
    response.raise_for_status()
    return response.json()


def test_managed_signer_is_scoped_encrypted_and_requires_order_review(clients, venue):
    a, b = clients
    approval = prepare(a, venue)
    assert status(a)["state"] == "pending" and not op(a)["signing"]
    assert status(b)["state"] == "disabled"
    assert b.post(P + BASE + "/confirm", json=approval).status_code == 404
    assert not venue.calls
    active = post(a, BASE + "/confirm", **approval)
    assert active["state"] == "active" and active["available"]
    assert active["agentName"] == venue.grants[0]["name"] and active["expiresAt"]
    assert active["agentAddress"] == venue.grants[0]["address"]
    assert "signature" not in json.dumps(active)
    assert len(venue.calls) == 1 and op(a)["signing"] and not op(b)["signing"]
    row = stored()
    raw = agent_keys.unseal(agent_keys.key(), row)
    assert raw and raw not in row["sealed"] and raw.hex() not in json.dumps(op(a))
    for changed in ({"owner": uuid4()}, {"id": uuid4()}, {"address": "0x" + "3" * 40}):
        assert not agent_keys.unseal(agent_keys.key(), row | changed)
    assert a.post(P + BASE + "/confirm", json=approval).status_code == 409
    post(a, "wallet", address=venue.address)
    assert op(a)["signing"]
    # The very same public account in another visitor's session needs its own consent.
    other = prepare(b, venue)
    assert venue.grants[1]["address"] != active["agentAddress"]
    assert venue.grants[1]["name"] != active["agentName"]
    assert (
        b.post(
            P + BASE + "/confirm", json=other | {"signature": approval["signature"]}
        ).status_code
        == 422
    )
    assert not op(b)["signing"] and len(venue.calls) == 1
    draft = post(a, "prepare", kind="order", side="buy", symbol="ETH", usd=20)
    assert draft["state"] == "review" and not venue.orders
    venue.data["replies"] = {
        "order": {
            "status": "ok",
            "response": {
                "data": {
                    "statuses": [
                        {
                            "filled": {
                                "oid": 5,
                                "totalSz": draft["spec"]["quantity"],
                                "avgPx": "2000",
                            }
                        }
                    ]
                }
            },
        }
    }
    assert post(a, "trade", id=draft["id"], operation="confirm")["state"] == "filled"
    assert len(venue.orders) == 1
    disabled = post(a, BASE + "/disable")
    assert (
        disabled["state"] == "disabled" and disabled["agentName"] == active["agentName"]
    )
    assert not op(a)["signing"] and len(venue.calls) == 1
    assert post(a, BASE + "/disable") == disabled


def test_parallel_confirm_sends_once_even_after_a_timeout(clients, venue):
    a, _ = clients
    approval = prepare(a, venue)
    venue.result = "timeout"
    with ThreadPoolExecutor(max_workers=3) as pool:
        replies = list(
            pool.map(lambda _: a.post(P + BASE + "/confirm", json=approval), range(3))
        )
    assert sorted(r.status_code for r in replies) == [200, 409, 409]
    assert next(r.json() for r in replies if r.is_success)["state"] == "unknown"
    assert not op(a)["signing"]
    assert (
        a.post(P + BASE + "/prepare", json={"address": venue.address}).status_code
        == 409
    )
    assert status(a)["state"] == "active"
    assert op(a)["signing"] and len(venue.calls) == 1


@pytest.mark.parametrize(
    "case", ["rebind", "disable", "expire", "wrong signer", "bad signature"]
)
def test_cancelled_expired_or_invalid_approvals_never_send(clients, venue, case):
    a, _ = clients
    approval = prepare(a, venue)
    if case == "rebind":
        post(a, "wallet", address="0x" + "4" * 40)
        post(a, "wallet", address=venue.address)
    elif case == "disable":
        post(a, BASE + "/disable")
        assert stored()["sealed"] is None
    elif case == "expire":
        with connect() as db:
            db.execute("UPDATE testnet_agents SET expires=now()-interval '1 second'")
    elif case == "wrong signer":
        approval["signature"] = (
            "0x"
            + Account.create()
            .sign_message(encode_defunct(text="wrong"))
            .signature.hex()
        )
    else:
        approval["signature"] = "not-a-signature"
    response = a.post(P + BASE + "/confirm", json=approval)
    assert response.status_code in (404, 409, 422)
    assert approval["signature"] not in response.text
    assert not op(a)["signing"] and not venue.calls


@pytest.mark.parametrize("case", ["revoked", "missing", "expired", "renamed"])
def test_revoked_grant_cannot_sign_an_existing_review(clients, venue, case):
    a, _ = clients
    post(a, BASE + "/confirm", **prepare(a, venue))
    draft = post(a, "prepare", kind="order", side="buy", symbol="ETH", usd=20)
    if case == "revoked":
        venue.role = "missing"
    elif case == "missing":
        venue.grants.clear()
    elif case == "expired":
        venue.grants[0]["validUntil"] = 1
    else:
        venue.grants[0]["name"] = "unrelated"
    assert post(a, "trade", id=draft["id"], operation="confirm")["state"] == "rejected"
    assert not venue.orders and status(a)["state"] == "revoked"
    assert not op(a)["signing"] and stored()["sealed"] is None


def test_rejection_and_unverified_results_cannot_activate(clients, venue):
    a, _ = clients
    venue.result = "err"
    first = prepare(a, venue)
    assert a.post(P + BASE + "/confirm", json=first).status_code == 409
    assert not op(a)["signing"] and stored()["sealed"] is None
    venue.result = "ok"
    venue.role = "timeout"
    assert post(a, BASE + "/confirm", **prepare(a, venue))["state"] == "unknown"
    assert a.get(P + BASE).status_code == 503 and not op(a)["signing"]
    assert post(a, BASE + "/disable")["state"] == "disabled" and len(venue.calls) == 2


def test_wrong_key_and_ciphertext_fail_closed(clients, venue, monkeypatch):
    a, _ = clients
    post(a, BASE + "/confirm", **prepare(a, venue))
    with monkeypatch.context() as patch:
        patch.setenv("PINGAI_AGENT_KEY", base64.b64encode(os.urandom(32)).decode())
        assert not op(a)["signing"] and not status(a)["available"]
    with connect() as db:
        db.execute("UPDATE testnet_agents SET sealed=%s", (os.urandom(60),))
    assert not op(a)["signing"] and not status(a)["available"]
    post(a, BASE + "/disable")
    monkeypatch.setenv("PINGAI_AGENT_KEY", "malformed")
    assert not status(a)["available"]
    assert (
        a.post(P + BASE + "/prepare", json={"address": venue.address}).status_code
        == 503
    )


@pytest.mark.parametrize(
    "flag",
    [
        "RAILWAY_PROJECT_ID",
        "PINGAI_PUBLIC_ORIGIN",
        "PINGAI_SERVICE_TOKEN",
        "SERVICE_TOKEN",
    ],
)
def test_manual_is_local_only_and_cannot_be_overwritten(
    clients, venue, monkeypatch, tmp_path, flag
):
    a, _ = clients
    owner = post(a, "identity")["id"]
    folder = tmp_path / ".local"
    folder.mkdir()
    config = {owner: dict(enabled=True, address=venue.address, agentKey="fixture")}
    path = folder / "testnet.json"
    path.write_text(json.dumps(config))
    path.chmod(0o600)
    (tmp_path / ".env").write_text("PINGAI_AGENT_KEY=" + os.environ["PINGAI_AGENT_KEY"])
    monkeypatch.delenv("PINGAI_AGENT_KEY")
    assert op(a)["signing"] and status(a)["manual"]
    assert (
        a.post(P + BASE + "/prepare", json={"address": venue.address}).status_code
        == 409
    )
    assert post(a, BASE + "/disable")["manual"] and op(a)["signing"]
    assert agent_keys.key()
    monkeypatch.setenv(flag, "hosted")
    assert not testnet.credentials(owner, venue.address)
    assert not agent_keys.key() and not venue.calls


def test_worker_rechecks_authority_after_activation(clients, venue, monkeypatch):
    from app import worker
    from app.automation import signals
    from tests.support.workspace import command, wait_for_job

    client, _ = clients
    post(client, BASE + "/confirm", **prepare(client, venue))
    draft = post(
        client,
        "prepare",
        kind="alert",
        symbol="ETH",
        threshold=100,
        direction="above",
        side="buy",
        usd=20,
        lasts="24h",
    )
    venue.role = "missing"
    assert (
        client.post(
            P + "command", json=dict(action="start", id=draft["id"], revision=1)
        ).status_code
        == 403
    )
    venue.role = "agent"
    assert command(client, draft)["state"] == "active"
    monkeypatch.setattr(signals, "quote", lambda _: ("2000", "fixture"))
    venue.grants.clear()
    wait_for_job(worker.once)
    (trade,) = op(client)["trades"]
    assert trade["state"] == "rejected" and not venue.orders


def test_disabling_while_preflight_runs_blocks_submission(clients, venue, monkeypatch):
    client, _ = clients
    post(client, BASE + "/confirm", **prepare(client, venue))
    draft = post(client, "prepare", kind="order", side="buy", symbol="ETH", usd=20)
    original = testnet.midpoint

    def disable(coin):
        post(client, BASE + "/disable")
        return original(coin)

    monkeypatch.setattr(testnet, "midpoint", disable)
    result = post(client, "trade", id=draft["id"], operation="confirm")
    assert result["state"] == "rejected" and not venue.orders
