"""A valid Testnet action may still contradict the user's explicit terms."""

import pytest

from tests.support.workspace import model, op, post, prepare

BUY = dict(kind="order", side="buy", usd=40)
SPOT = BUY | dict(market="spot", symbol="@107")
TWAP = dict(kind="twap", symbol="ETH", side="buy", usd=40, minutes=5)
CANCEL = dict(kind="twap_cancel", symbol="ETH", twapId="81")
SELL = dict(kind="order", symbol="ETH", side="sell", usd=40, reduce=False)


@pytest.fixture
def venue(signed_exchange):
    _, _, data, sent = signed_exchange
    # Both markets are listed, funded and eligible. Rejecting an unknown coin
    # would not prove that the review belongs to the requested market.
    data["spotMeta"] = dict(
        tokens=[
            dict(index=0, name="USDC", szDecimals=8),
            dict(index=125, name="FQ", szDecimals=4),
            dict(index=1105, name="HYPE", szDecimals=4),
        ],
        universe=[
            dict(index=107, name="@107", tokens=[125, 0]),
            dict(index=1035, name="@1035", tokens=[1105, 0]),
        ],
    )
    data["allMids"].update({"@107": "1", "@1035": "20"})
    data["spotClearinghouseState"] = dict(
        balances=[dict(coin="USDC", token=0, total="200", hold="1")]
    )
    data["replies"] = {
        "twapOrder": dict(
            status="ok",
            response=dict(
                type="twapOrder", data=dict(status=dict(running=dict(twapId=81)))
            ),
        )
    }
    return sent


@pytest.mark.parametrize(
    "question,proposal,allowed",
    [
        ("现在买入40美元 HYPE/USDC 现货。", SPOT, False),
        ("现在买入40美元 HYPE 现货。", SPOT, False),
        ("现在买入40美元 ETH 永续。", SELL, False),
        ("使用 TWAP 在30分钟内买入40美元 ETH。", TWAP, False),
        ("不要用 TWAP，立即一次性买入40美元 ETH。", TWAP, False),
        ("取消 ETH TWAP 82", CANCEL, False),
        ("现在买入40美元 FQ/USDC 现货。", SPOT, True),
        ("现在买入40美元 HYPE 现货。", SPOT | dict(symbol="@1035"), True),
        ("现在卖出开空40美元 ETH 永续。", SELL, True),
        ("使用 TWAP 在5分钟内买入40美元 ETH。", TWAP, True),
        ("取消 ETH TWAP 81", CANCEL, True),
    ],
)
def test_only_matching_terms_reach_review(
    clients, venue, monkeypatch, question, proposal, allowed
):
    a, _ = clients
    if proposal["kind"] == "twap_cancel":
        parent = post(a, "prepare", **TWAP)
        accepted = post(a, "trade", id=parent["id"], operation="confirm")
        assert accepted["state"] == "twap_active"
        assert accepted["result"]["twapId"] == "81" and len(venue) == 1

    before = [t["id"] for t in op(a)["trades"]]
    calls = len(venue)
    model(monkeypatch, prepare(**proposal), "Clarify.")
    reply = post(a, "chat", session_id="terms", question=question)
    trades = op(a)["trades"]
    assert len(venue) == calls
    if not allowed:
        assert not reply["approval"] and not reply["actions"]
        assert [t["id"] for t in trades] == before
        return

    (card,) = [t for t in trades if t["id"] not in before]
    assert card["state"] == "review" and card["id"] == reply["approval"]["id"]
    spec = card["spec"]
    assert spec["symbol"] == proposal["symbol"] and spec["action"] == proposal["kind"]
    for key in ("market", "twapId", "minutes", "side"):
        if key in proposal:
            assert spec[key] == proposal[key]
