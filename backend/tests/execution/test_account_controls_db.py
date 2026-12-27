"""No private keys or external calls. Simulate wallet recovery and venue replies."""

from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from hyperliquid.utils.constants import TESTNET_API_URL

from app.database import connect
from app.execution import account_actions as actions

P = "/api/v1/account/"
USER = "0x" + "1" * 40
VALIDATOR = "0x" + "2" * 40
SIG = "0x" + "12" * 64 + "1b"
MOVE = {"kind": "toPerp", "amount": "1.01"}


@pytest.fixture
def venue(clients, monkeypatch):
    a, b = clients
    for client in (a, b):
        client.post("/api/v1/wallet", json={"address": USER}).raise_for_status()
    info = {
        "spotClearinghouseState": {
            "balances": [dict(coin="USDC", total="4", hold="2")]
        },
        "clearinghouseState": {"withdrawable": "3"},
        "userAbstraction": "unifiedAccount",
        "delegatorSummary": {"undelegated": "5.2"},
        "delegations": [
            dict(validator=VALIDATOR, amount="1.1", lockedUntilTimestamp=0)
        ],
        "validatorSummaries": [
            dict(validator=VALIDATOR, isActive=True, name="Validator")
        ],
        "userVaultEquities": [dict(vaultAddress=VALIDATOR, equity="3.4")],
        "vaultDetails": dict(
            vaultAddress=VALIDATOR,
            name="Demo",
            followers=[dict(user=USER, lockupUntil=55)],
        ),
    }
    calls = []

    def fake(name, **params):
        if name != "validatorSummaries":
            assert params["user"] == USER
        return info[name]

    def exchange(url, json, **kw):
        assert url == TESTNET_API_URL + "/exchange" and not kw["follow_redirects"]
        assert json["nonce"] == json["action"]["nonce"]
        calls.append(json["action"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json=dict(status="ok", response={"type": "default"}),
        )

    monkeypatch.setattr(actions.hyperliquid, "info", fake)
    monkeypatch.setattr(actions.httpx, "post", exchange)
    monkeypatch.setattr(actions.Account, "recover_message", lambda *a, **kw: USER)
    return a, b, info, calls


def prepare(a, intent=MOVE):
    r = a.post(P + "prepare", json={"address": USER, "intent": intent})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize(
    "intent,wire",
    [
        (MOVE, dict(type="usdClassTransfer", amount="1.01", toPerp=True)),
        (
            dict(kind="toSpot", amount="0.000001"),
            dict(type="usdClassTransfer", amount="0.000001", toPerp=False),
        ),
        (
            dict(kind="delegate", amount="1.00000001", validator=VALIDATOR),
            dict(
                type="tokenDelegate",
                validator=VALIDATOR,
                wei=100000001,
                isUndelegate=False,
            ),
        ),
        (
            dict(kind="undelegate", amount="0.01", validator=VALIDATOR),
            dict(
                type="tokenDelegate",
                validator=VALIDATOR,
                wei=1000000,
                isUndelegate=True,
            ),
        ),
        (
            dict(kind="mode", mode="portfolioMargin"),
            dict(type="userSetAbstraction", user=USER, abstraction="portfolioMargin"),
        ),
    ],
)
def test_testnet_only_exact_payload_once(venue, intent, wire):
    a, b, _, calls = venue
    draft = prepare(a, intent)
    assert not calls and "typedData" not in draft
    confirm = dict(id=draft["id"], signature=SIG)
    assert b.post(P + "confirm", json=confirm).status_code == 404
    assert a.post(P + "confirm", json=confirm | {"action": wire}).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda _: a.post(P + "confirm", json=confirm), range(2)))
    assert sorted(r.status_code for r in rows) == [200, 409]
    assert calls == [
        dict(
            **wire,
            signatureChainId="0x66eee",
            hyperliquidChain="Testnet",
            nonce=draft["nonce"],
        )
    ]
    assert actions.typed(calls[0])["domain"]["chainId"] == 421614
    assert a.get(P + "controls").json()["latest"]["state"] == "accepted"
    assert b.get(P + "controls").json()["latest"] is None


def test_replaced_rebound_expired_and_bad_signer(venue, monkeypatch):
    a, _, _, calls = venue

    def submit(draft):
        return a.post(
            P + "confirm", json=dict(id=draft["id"], signature=SIG)
        ).status_code

    stale, other = prepare(a), prepare(a)
    assert submit(stale) == 409
    a.post("/api/v1/wallet", json={"address": None}).raise_for_status()
    a.post("/api/v1/wallet", json={"address": USER}).raise_for_status()
    assert submit(other) == 409
    old = prepare(a)
    with connect() as db:
        db.execute("UPDATE testnet_controls SET expires=now()")
    assert submit(old) == 409
    monkeypatch.setattr(actions.Account, "recover_message", lambda *a, **k: VALIDATOR)
    assert submit(prepare(a)) == 422
    assert not calls


def test_invalid_intent_and_unavailable_balance(venue):
    a, _, info, calls = venue
    for intent in [
        MOVE | {"destination": VALIDATOR},
        MOVE | {"amount": "0"},
        MOVE | {"amount": "1e3"},
        MOVE | {"kind": "withdraw3"},
        MOVE | {"amount": "0.0000001"},
        dict(kind="delegate", validator=USER, amount="1"),
    ]:
        assert (
            a.post(P + "prepare", json=dict(address=USER, intent=intent)).status_code
            == 422
        )
    draft = prepare(a)
    info["spotClearinghouseState"]["balances"][0]["hold"] = "3.9"
    assert (
        a.post(P + "confirm", json=dict(id=draft["id"], signature=SIG)).status_code
        == 409
    )
    info["delegations"][0]["lockedUntilTimestamp"] = 9999999999999
    undelegate = dict(kind="undelegate", validator=VALIDATOR, amount="1")
    assert (
        a.post(P + "prepare", json=dict(address=USER, intent=undelegate)).status_code
        == 409
    )
    assert not calls


def test_timeout_blocks_resubmission(venue, monkeypatch):
    a, _, _, calls = venue

    def timeout(*args, **kwargs):
        calls.append(1)
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(actions.httpx, "post", timeout)
    body = dict(id=prepare(a)["id"], signature=SIG)
    assert a.post(P + "confirm", json=body).json()["state"] == "unknown"
    assert a.post(P + "confirm", json=body).status_code == 409
    assert (
        a.post(P + "prepare", json=dict(address=USER, intent=MOVE)).status_code == 409
    )
    assert calls == [1]


def test_vault_reads_only(venue):
    a, _, _, calls = venue
    assert (
        a.post(P + "inspect", json=dict(address=USER, section="vaults")).json()["data"][
            "vaults"
        ][0]["equity"]
        == "3.4"
    )
    assert (
        a.post(
            P + "inspect", json=dict(address=USER, section="vault", vault=VALIDATOR)
        ).json()["data"]["lockedUntil"]
        == 55
    )
    assert (
        a.post(
            P + "inspect", json=dict(address=VALIDATOR, section="vaults")
        ).status_code
        == 409
    )
    assert not calls
