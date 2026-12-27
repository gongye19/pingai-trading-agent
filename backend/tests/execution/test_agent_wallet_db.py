"""Ephemeral test identities and offline Testnet exchange, including SDK parity."""

import base64
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from eth_account import Account
from eth_account.messages import encode_defunct, encode_typed_data
from hyperliquid.utils.signing import sign_agent

from app import worker
from app.automation import signals, strategies
from app.database import connect
from app.execution import agent_keys, testnet
from app.market import hyperliquid
from tests.support.proposals import proposal
from tests.support.workspace import P, command, op, post, wait_for_job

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
    disabled = post(a, BASE + "/disable", id=approval["id"])
    assert (
        disabled["state"] == "disabled" and disabled["agentName"] == active["agentName"]
    )
    assert not op(a)["signing"] and len(venue.calls) == 1
    assert post(a, BASE + "/disable", id=approval["id"]) == disabled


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
        post(a, BASE + "/disable", id=approval["id"])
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
    expected = {"rebind": 404, "disable": 409, "expire": 409}
    assert response.status_code == expected.get(case, 422)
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
    pending = post(a, BASE + "/confirm", **prepare(a, venue))
    assert pending["state"] == "unknown"
    assert a.get(P + BASE).status_code == 503 and not op(a)["signing"]
    assert (
        post(a, BASE + "/disable", id=pending["id"])["state"] == "disabled"
        and len(venue.calls) == 2
    )


def test_wrong_key_and_ciphertext_fail_closed(clients, venue, monkeypatch):
    a, _ = clients
    post(a, BASE + "/confirm", **prepare(a, venue))
    with monkeypatch.context() as patch:
        patch.setenv("PINGAI_AGENT_KEY", base64.b64encode(os.urandom(32)).decode())
        assert not op(a)["signing"] and not status(a)["available"]
    with connect() as db:
        db.execute("UPDATE testnet_agents SET sealed=%s", (os.urandom(60),))
    assert not op(a)["signing"] and not status(a)["available"]
    post(a, BASE + "/disable", id=str(stored()["id"]))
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
    assert a.post(P + BASE + "/disable", json={"id": str(uuid4())}).status_code == 409
    assert status(a)["manual"] and op(a)["signing"]
    assert agent_keys.key()
    monkeypatch.setenv(flag, "hosted")
    assert not testnet.credentials(owner, venue.address)
    assert not agent_keys.key() and not venue.calls


def test_worker_rechecks_authority_after_activation(clients, venue, monkeypatch):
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
        post(client, BASE + "/disable", id=draft["spec"]["agentId"])
        return original(coin)

    monkeypatch.setattr(testnet, "midpoint", disable)
    result = post(client, "trade", id=draft["id"], operation="confirm")
    assert result["state"] == "rejected" and not venue.orders


def test_rebinding_same_address_does_not_reauthorize_order(clients, venue):
    a, _ = clients
    first = prepare(a, venue)
    post(a, BASE + "/confirm", **first)
    draft = post(a, "prepare", kind="order", side="buy", symbol="ETH", usd=20)
    post(a, "wallet", address="0x" + "4" * 40)
    assert a.post(P + BASE + "/confirm", json=first).status_code == 404
    post(a, "wallet", address=venue.address)
    post(a, BASE + "/confirm", **prepare(a, venue))
    body = dict(id=draft["id"], operation="confirm")
    assert a.post(P + "trade", json=body).status_code == 409
    assert not venue.orders


def test_stale_disable_and_order_cannot_touch_replacement(clients, venue):
    a, b = clients
    assert status(a)["id"] is None and op(a)["agentId"] is None
    first = prepare(a, venue)
    key = dict(id=first["id"])
    assert status(a)["id"] == first["id"]
    assert post(a, BASE + "/confirm", **first)["id"] == first["id"]
    draft = post(a, "prepare", kind="order", side="buy", symbol="ETH", usd=20)
    body = dict(id=draft["id"], operation="confirm")
    path = P + BASE + "/disable"
    for invalid in ({}, {"id": None}, {"id": "wrong"}):
        assert a.post(path, json=invalid).status_code == 422
    assert b.post(path, json=key).status_code == 409
    assert op(a)["agentId"] == first["id"] == draft["spec"]["agentId"]
    disabled = post(a, BASE + "/disable", **key)
    assert disabled["id"] == first["id"] and disabled["state"] == "disabled"
    assert post(a, BASE + "/disable", **key) == disabled
    assert a.post(P + "trade", json=body).status_code == 403
    second = prepare(a, venue)
    assert a.post(path, json=key).status_code == 409
    post(a, BASE + "/confirm", **second)
    assert a.post(path, json=key).status_code == 409
    assert status(a)["id"] == second["id"] == op(a)["agentId"]
    assert a.post(P + "trade", json=body).status_code == 409
    assert not venue.orders
    fresh = post(a, "prepare", kind="cancel", oid="123")
    assert post(a, "trade", id=fresh["id"], operation="confirm")["state"] == "cancelled"
    assert [o["type"] for o in venue.orders] == ["cancel"]


def automation(client, kind):
    if kind == "strategy":
        return post(
            client, "prepare", **proposal(client, "ETH"), executionMode="testnet"
        )
    return post(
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


@pytest.mark.parametrize("kind", ["alert", "strategy"])
@pytest.mark.parametrize("switch", ["disable", "rebind"])
def test_replacement_never_inherits_automation(
    clients, venue, monkeypatch, kind, switch
):
    a, _ = clients
    first = post(a, BASE + "/confirm", **prepare(a, venue))
    draft = automation(a, kind)
    active = command(a, automation(a, kind))
    paused = command(a, command(a, automation(a, kind)), "pause")
    if switch == "disable":
        post(a, BASE + "/disable", id=first["id"])
    else:
        post(a, "wallet", address=None)
        post(a, "wallet", address=venue.address)
    new = post(a, BASE + "/confirm", **prepare(a, venue))
    for card, action in [(draft, "start"), (active, "run"), (paused, "resume")]:
        assert card["spec"]["agentId"] == first["id"] != new["id"]
        body = dict(action=action, id=card["id"], revision=card["revision"])
        assert a.post(P + "command", json=body).status_code == 409

    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()

    def signal(job):
        result = dict(through=yesterday, last=yesterday, canEnter=True, price="2000")
        return job["result"] | result, "ETH buy", {}

    monkeypatch.setattr(strategies, "evaluate", signal)
    monkeypatch.setattr(signals, "quote", lambda _: ("2000", "fixture"))
    wait_for_job(worker.once)
    items = {item["id"]: item for item in op(a)["items"]}
    if kind == "strategy":
        assert items[active["id"]]["result"]["canEnter"]
        buy = dict(
            kind="order", symbol="ETH", side="buy", usd=50, strategy=active["id"]
        )
        assert a.post(P + "prepare", json=buy).status_code == 409
        command(a, items[active["id"]], "pause")
    else:
        assert items[active["id"]]["state"] == "completed"
    command(a, paused, "cancel")
    assert not venue.orders and not op(a)["trades"]
    command(a, automation(a, kind))
    wait_for_job(worker.once)
    assert len(venue.orders) == 1
    assert op(a)["trades"][0]["spec"]["agentId"] == new["id"]


def test_untagged_reviews_only_work_with_manual_signing(clients, venue, monkeypatch):
    a, _ = clients
    local = {"agentKey": Account.create().key}
    with monkeypatch.context() as patch:
        patch.setattr(agent_keys, "manual", lambda owner, address: local)
        draft = post(a, "prepare", kind="cancel", oid="123")
        alert = automation(a, "alert")
        strategy = automation(a, "strategy")
        assert op(a)["agentId"] is None
        assert all("agentId" not in row["spec"] for row in (draft, alert, strategy))
    grant = post(a, BASE + "/confirm", **prepare(a, venue))
    confirm = dict(id=draft["id"], operation="confirm")
    assert a.post(P + "trade", json=confirm).status_code == 409
    for item in (alert, strategy):
        start = dict(id=item["id"], revision=item["revision"], action="start")
        assert a.post(P + "command", json=start).status_code == 409
    assert not venue.orders
    post(a, BASE + "/disable", id=grant["id"])
    monkeypatch.setattr(agent_keys, "manual", lambda owner, address: local)
    assert post(a, "trade", **confirm)["state"] == "cancelled"
    for item in (alert, strategy):
        assert command(a, item)["state"] == "active"


def test_replacement_between_confirmation_and_preflight_refuses_order(
    clients, venue, monkeypatch
):
    a, _ = clients
    old = post(a, BASE + "/confirm", **prepare(a, venue))
    draft = post(a, "prepare", kind="order", side="buy", symbol="ETH", usd=20)
    submit = testnet.submit

    def rotate(row):
        post(a, BASE + "/disable", id=old["id"])
        post(a, BASE + "/confirm", **prepare(a, venue))
        return submit(row)

    monkeypatch.setattr(testnet, "submit", rotate)
    result = post(a, "trade", id=draft["id"], operation="confirm")
    assert result["state"] == "rejected" and not venue.orders
