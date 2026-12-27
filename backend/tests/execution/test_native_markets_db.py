"""Review to SDK wire and reconciliation using only a synthetic Testnet venue."""

from decimal import Decimal

import pytest
from hyperliquid.api import API

from app.market import hyperliquid, markets
from tests.support.workspace import P, model, op, post, prepare

SPOT = dict(market="spot", symbol="@107")
PERP = dict(market="perp", symbol="ETH")
MAKER = dict(kind="order", side="buy", usd=40, limit=1990, postOnly=True)
TWAP = dict(kind="twap", side="buy", usd=100, minutes=5, randomize=True)
CANCEL = dict(kind="twap_cancel", twapId="77738308")


@pytest.fixture
def venue(signed_exchange, monkeypatch):
    address, cfg, info, sent = signed_exchange
    # Deliberately sparse, unordered token IDs. Spot ETH and perp ETH coexist.
    info["spotMeta"] = dict(
        tokens=[
            dict(index=76, name="ETH", szDecimals=5),
            dict(index=0, name="USDC", szDecimals=8),
            dict(index=2, name="PURR", szDecimals=0),
        ],
        universe=[
            dict(index=107, name="@107", tokens=[76, 0], isCanonical=True),
            dict(index=0, name="PURR/USDC", tokens=[2, 0], isCanonical=True),
        ],
    )
    info["allMids"].update({"@107": "2001", "PURR/USDC": "1"})
    info["spotClearinghouseState"] = dict(
        balances=[
            dict(coin="USDC", token=0, total="500", hold="0"),
            dict(coin="ETH", token=76, total="1", hold="0"),
        ]
    )
    rows = markets.directory()
    for base, coin, digits, index in [
        ("ETH", "@107", 5, 107),
        ("PURR", "PURR/USDC", 0, 0),
    ]:
        rows.append(
            dict(
                base=base,
                coin=coin,
                dex="spot",
                kind="spot",
                quote="USDC",
                szDecimals=digits,
                canonical=True,
                delisted=False,
                index=index,
                asset=10000 + index,
            )
        )
    monkeypatch.setattr(markets, "directory", lambda: rows)
    info["replies"] = {
        "order": dict(
            status="ok",
            response=dict(
                type="order", data=dict(statuses=[dict(resting=dict(oid=501))])
            ),
        ),
        "twapOrder": dict(
            status="ok",
            response=dict(
                type="twapOrder", data=dict(status=dict(running=dict(twapId=77738308)))
            ),
        ),
        "twapCancel": dict(
            status="ok", response=dict(type="twapCancel", data=dict(status="success"))
        ),
    }
    return address, cfg, info, sent


def review(a, b, action):
    card = post(a, "prepare", **action)
    assert card["state"] == "review"
    assert card["spec"]["symbol"] == action["symbol"]
    decision = dict(id=card["id"], operation="confirm")
    assert b.post(P + "trade", json=decision).status_code == 404
    return card, decision


@pytest.mark.parametrize("market,asset", [(SPOT, 10107), (PERP, 0)])
def test_post_only_binds_the_reviewed_market_on_the_wire(clients, venue, market, asset):
    a, b = clients
    _, _, info, sent = venue
    card, decision = review(a, b, market | MAKER)
    spec = card["spec"]
    assert spec["market"] == market["market"] and spec["tif"] == "Alo"
    assert not sent
    order = post(a, "trade", **decision)
    assert order["state"] == "resting"
    post(a, "trade", **decision)
    (request,) = sent
    (wire,) = request["orders"]
    assert wire["a"] == asset and wire["t"] == {"limit": {"tif": "Alo"}}
    assert wire["b"] and not wire["r"] and Decimal(wire["p"]) == 1990
    assert Decimal(wire["s"]) == Decimal(spec["quantity"])
    info["openOrders"].append(
        dict(coin=market["symbol"], oid=501, sz=wire["s"], limitPx=wire["p"], side="B")
    )
    _, stop = review(a, b, market | dict(kind="cancel", oid="501"))
    assert len(sent) == 1
    post(a, "trade", **stop)
    post(a, "trade", **stop)
    assert len(sent) == 2 and sent[1]["cancels"] == [{"a": asset, "o": 501}]


@pytest.mark.parametrize("market,asset", [(SPOT, 10107), (PERP, 0)])
def test_twap_ack_is_not_a_fill_and_only_its_owner_can_cancel(
    clients, venue, market, asset
):
    a, b = clients
    address, _, _, sent = venue
    post(b, "wallet", address=address)
    card, decision = review(a, b, market | TWAP)
    assert not sent
    first = post(a, "trade", **decision)
    assert (
        first["state"] == "twap_active"
        and first["result"]["twapId"] == CANCEL["twapId"]
    )
    assert not first["result"].get("fills")
    post(a, "trade", **decision)
    (request,) = sent
    assert request["type"] == "twapOrder"
    wire = request["twap"]
    assert wire["a"] == asset and wire["m"] == 5 and wire["t"] is True
    assert wire["b"] and not wire["r"]
    assert Decimal(wire["s"]) == Decimal(card["spec"]["quantity"])
    other = SPOT if market == PERP else PERP
    for client, fields in [(b, market), (a, other)]:
        assert client.post(P + "prepare", json=fields | CANCEL).status_code in (
            403,
            404,
            409,
            422,
        )
    _, stop = review(a, b, market | CANCEL)
    assert len(sent) == 1
    assert post(a, "trade", **stop)["state"] == "cancelled"
    post(a, "trade", **stop)
    assert len(sent) == 2 and sent[1] == dict(type="twapCancel", a=asset, t=77738308)


def test_unknown_twap_does_not_poll_regular_orders_or_retry(
    clients, venue, monkeypatch
):
    a, b = clients
    sent = venue[-1]
    api = API.post
    info = hyperliquid.info
    reads = []

    def log_read(name, **kw):
        reads.append(name)
        return info(name, **kw)

    monkeypatch.setattr(hyperliquid, "info", log_read)

    def timeout(self, path, payload=None):
        if path == "/exchange":
            api(self, path, payload)
            raise TimeoutError()
        reads.append(payload["type"])
        return api(self, path, payload)

    monkeypatch.setattr(API, "post", timeout)
    _, decision = review(a, b, PERP | TWAP)
    for operation in ("confirm", "reconcile", "confirm", "reconcile"):
        assert (
            post(a, "trade", id=decision["id"], operation=operation)["state"]
            == "unknown"
        )
    assert len(sent) == 1 and sent[0]["type"] == "twapOrder"
    assert "orderStatus" not in reads


@pytest.mark.parametrize("action", [SPOT | MAKER, PERP | TWAP])
def test_review_loses_signing_authority(clients, venue, action):
    a, b = clients
    _, cfg, _, sent = venue
    _, decision = review(a, b, action)
    cfg.clear()
    assert a.post(P + "trade", json=decision).status_code == 403
    assert not sent and op(a)["trades"][0]["state"] == "review"


def test_wrong_market_and_mainnet_never_produce_a_review(clients, venue):
    a, _ = clients
    for action in (
        MAKER | SPOT | dict(network="mainnet"),
        TWAP | PERP | dict(network="mainnet"),
        MAKER | SPOT | dict(symbol="ETH"),
        MAKER | PERP | dict(symbol="@107"),
        MAKER | SPOT | dict(limit=None),
        TWAP | SPOT | dict(reduce=True),
        TWAP | PERP | dict(minutes=4),
        TWAP | PERP | dict(minutes=1441),
    ):
        assert a.post(P + "prepare", json=action).status_code in (400, 403, 409, 422)
    assert not venue[-1] and not op(a)["trades"]


def test_spot_order_chat_approval_does_not_route_to_same_named_perp(
    clients, venue, monkeypatch
):
    a, b = clients
    model(monkeypatch, prepare(**(MAKER | SPOT)), "Resting.")
    reply = post(
        a,
        "chat",
        session_id="s",
        question="现在以1990美元限价只挂单买入40美元 ETH 现货 @107。",
    )
    assert reply["approval"] and not venue[-1]
    decision = dict(run=reply["approval"]["run"], approve=True)
    assert b.post(P + "chat/approve", json=decision).status_code == 404
    post(a, "chat/approve", **decision)
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    (request,) = venue[-1]
    assert request["orders"][0]["a"] == 10107
