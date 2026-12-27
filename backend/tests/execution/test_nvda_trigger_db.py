"""Exercise the Worker and signed SDK actions against a synthetic builder perp."""

from decimal import Decimal
from uuid import uuid4

import pytest
from hyperliquid.api import API

from app import worker
from app.execution import testnet
from app.market import hyperliquid
from tests.support.nvda import COIN, CONTRACT, INFERRED, configure
from tests.support.workspace import P, command, force_due, op, post, wait_for_job


@pytest.fixture
def venue(signed_exchange, monkeypatch):
    address, cfg, info, sent = signed_exchange
    configure(signed_exchange, monkeypatch)
    info["replies"]["order"] = {
        "status": "ok",
        "response": {
            "data": {"statuses": [{"filled": dict(oid=722, avgPx="205", totalSz="1")}]}
        },
    }
    # A write acknowledgement alone is not evidence that the terms took effect.
    checks = []
    original = hyperliquid.info
    sdk = API.post
    info["activeAssetData"] = dict(
        user=address, coin=COIN, leverage=dict(type="isolated", value=5), markPx="205"
    )

    def asset(params):
        checks.append((params.get("user"), params.get("coin"), len(sent)))
        if not sent:
            return info["activeAssetData"] | {"leverage": dict(type="cross", value=2)}
        return info["activeAssetData"]

    def read(kind, **params):
        if kind == "activeAssetData":
            return asset(params)
        return original(kind, **params)

    def send(client, url_path, payload=None):
        if url_path == "/info" and payload["type"] == "activeAssetData":
            return asset(payload)
        result = sdk(client, url_path, payload)
        if url_path == "/exchange" and payload["action"]["type"] == "updateLeverage":
            if info.get("lose_response"):
                raise TimeoutError
            if info.get("revoke"):
                info["userRole"] = {"role": "missing"}
        return result

    monkeypatch.setattr(hyperliquid, "info", read)
    monkeypatch.setattr(API, "post", send)
    return checks


def start(client, exchange):
    address, cfg, _, sent = exchange
    cfg["maxOrderUsd"] = 300
    draft = post(client, "prepare", **CONTRACT)
    assert draft["spec"]["account"] == address
    assert draft["spec"]["quantity"] == "1" and not draft["spec"].get("usd")
    active = command(client, draft)
    assert active["state"] == "active" and not sent
    return active


def test_trigger_verifies_leverage_before_exact_size_order(
    clients, signed_exchange, venue
):
    a, _ = clients
    address, _, info, sent = signed_exchange
    start(a, signed_exchange)
    wait_for_job(worker.once)
    assert op(a)["items"][0]["state"] == "active"
    assert not sent and not op(a)["trades"]
    # A gap above 200 must not turn one contract into a 200 USD order.
    info["allMids"][COIN] = "205"
    force_due()
    wait_for_job(worker.once)
    assert not worker.once()
    leverage, order = sent
    assert leverage == dict(
        type="updateLeverage", asset=110000, isCross=False, leverage=5
    )
    assert (address, COIN, 1) in venue
    assert order["type"] == "order"
    (entry,) = order["orders"]
    assert entry["a"] == 110000 and entry["b"] and not entry["r"]
    assert Decimal(entry["s"]) == 1
    fresh = op(a)
    assert fresh["items"][0]["state"] == "completed"
    assert [r["state"] for r in fresh["trades"] if r["spec"]["action"] == "order"] == [
        "filled"
    ]


@pytest.mark.parametrize(
    "failure",
    ["reject", "timeout", "wrong-mode", "wrong-value", "revoked-after-update"],
)
def test_failed_leverage_or_lost_authority_cannot_place_order(
    clients, signed_exchange, venue, failure
):
    a, _ = clients
    _, _, info, sent = signed_exchange
    start(a, signed_exchange)
    info["allMids"][COIN] = "205"
    if failure == "reject":
        info["replies"]["updateLeverage"] = {
            "status": "err",
            "response": "fixture refusal",
        }
    elif failure == "timeout":
        info["lose_response"] = True
    elif failure == "wrong-mode":
        info["activeAssetData"]["leverage"]["type"] = "cross"
    elif failure == "wrong-value":
        info["activeAssetData"]["leverage"]["value"] = 3
    else:
        info["revoke"] = True
    wait_for_job(worker.once)
    force_due()
    worker.once()
    assert [r["type"] for r in sent] == ["updateLeverage"]
    fresh = op(a)
    assert not any(t["state"] == "filled" for t in fresh["trades"])
    assert fresh["notifications"]


@pytest.mark.parametrize("failure", ["revoked", "removed", "position", "lower-cap"])
def test_trigger_rechecks_before_any_signed_write(
    clients, signed_exchange, venue, failure
):
    a, _ = clients
    _, cfg, info, sent = signed_exchange
    start(a, signed_exchange)
    info["allMids"][COIN] = "205"
    if failure == "revoked":
        info["userRole"] = {"role": "missing"}
    elif failure == "removed":
        cfg.clear()
    elif failure == "position":
        info["clearinghouseState"]["assetPositions"] = [
            {"position": {"coin": COIN, "szi": "0.2"}}
        ]
    else:
        del cfg["maxOrderUsd"]
    wait_for_job(worker.once)
    assert not sent
    assert op(a)["notifications"]


def test_same_account_reauthorization_needs_a_new_review(
    clients, signed_exchange, venue, monkeypatch
):
    a, _ = clients
    _, cfg, info, sent = signed_exchange
    monkeypatch.setattr(testnet, "managed_authorized", lambda *args: True)
    cfg["managed"] = uuid4()
    active = start(a, signed_exchange)
    assert active["spec"]["agentId"] == str(cfg["managed"])
    cfg["managed"] = uuid4()
    info["allMids"][COIN] = "205"
    wait_for_job(worker.once)
    assert not sent and op(a)["notifications"]


def test_default_cap_does_not_expand_for_one_contract(clients, signed_exchange, venue):
    a, _ = clients
    _, cfg, info, sent = signed_exchange
    res = a.post(P + "prepare", json=CONTRACT)
    if res.is_success:
        draft = res.json()
        confirm = a.post(
            P + "command",
            json=dict(id=draft["id"], revision=draft["revision"], action="start"),
        )
        if confirm.is_success:
            info["allMids"][COIN] = "205"
            wait_for_job(worker.once)
            assert op(a)["notifications"]
        else:
            assert confirm.status_code in (403, 409, 422)
    else:
        assert res.status_code in (403, 409, 422)
        assert isinstance(res.json()["detail"], str)  # Not a schema mismatch.
    assert not sent and cfg.get("maxOrderUsd", 100) == 100


@pytest.mark.parametrize(
    "fields", [dict(quantity="1"), dict(leverage=5), dict(cross=False)]
)
def test_reject_mixed_units_or_unpaired_leverage(
    clients, venue, signed_exchange, fields
):
    a, _ = clients
    body = INFERRED | dict(usd=50) | fields
    assert a.post(P + "prepare", json=body).status_code == 422
    assert not op(a)["items"] and not signed_exchange[-1]


@pytest.mark.parametrize("extra", [{}, dict(leverage=5, cross=False)])
def test_amount_terms_keep_only_explicit_margin_settings(
    clients, venue, signed_exchange, extra
):
    a, _ = clients
    spec = post(a, "prepare", **(INFERRED | dict(usd=50) | extra))["spec"]
    assert spec["usd"] == 50 and not spec.get("quantity")
    assert {k: spec[k] for k in ("leverage", "cross") if k in spec} == extra
    assert not signed_exchange[-1]
