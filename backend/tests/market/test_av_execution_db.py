"""AV-03. A research feed must not price an order, even if Testnet is down."""

import httpx
import pytest

from app.conversation import tools
from app.errors import NotFound, Unavailable
from app.market import markets, quotes
from tests.support.workspace import P, model, op, post, prepare


@pytest.mark.parametrize("premium", ["0", "1"], ids=["standard", "premium"])
@pytest.mark.parametrize("available", [True, False], ids=["mid", "no-mid"])
def test_testnet_price_chart_and_approval_ignore_research_key(
    clients, premium, signed_exchange, monkeypatch, available
):
    owner, other = clients
    _, _, info, sent = signed_exchange
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "offline-fixture-only")
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", premium)
    monkeypatch.setattr(markets, "_cache", {})
    calls = []

    def unexpected(*args, **kwargs):
        calls.append("research")
        pytest.fail("Testnet read consulted an external research source")

    monkeypatch.setattr(httpx, "get", unexpected)
    monkeypatch.setattr(
        markets,
        "candles",
        lambda coin, interval, count: {
            "source": "Hyperliquid Testnet",
            "candles": [
                dict(
                    t="2026-01-02T09:00:00+00:00",
                    open="1995",
                    low="1994",
                    high="2002",
                    close="1998",
                )
            ],
        },
    )
    chart = quotes.chart("hl:ETH", "1D")
    assert chart.venue == "hyperliquid-testnet" and chart.symbol == "hl:ETH"
    assert chart.currency == "USDC" and chart.price == 1998
    assert "Hyperliquid Testnet" in chart.source
    if available:
        quote = tools.quote("ETH")
        assert quote["price"] == "2000" and "Testnet" in quote["source"]
    else:
        info["allMids"].clear()
        with pytest.raises(Unavailable):
            tools.quote("ETH")
        # A new range cannot reuse the 1D chart or query public research prices.
        monkeypatch.setattr(markets, "candles", lambda *args: {"candles": []})
        with pytest.raises(NotFound):
            quotes.chart("hl:ETH", "90D")
    model(
        monkeypatch,
        prepare(kind="order", symbol="ETH", side="buy", usd=20),
        "Check receipt.",
    )
    reply = post(owner, "chat", question="Buy $20 of ETH on Testnet", session_id="av")
    assert not sent and not calls and not op(other)["trades"]
    if not available:
        assert (
            not reply["approval"] and not reply["actions"] and not op(owner)["trades"]
        )
        return
    (card,) = reply["actions"]
    assert card["id"] == reply["approval"]["id"] and card["state"] == "review"
    decision = dict(run=reply["approval"]["run"], approve=True)
    assert other.post(P + "chat/approve", json=decision).status_code == 404
    assert not sent
    info["replies"] = {
        "order": {
            "status": "ok",
            "response": {
                "data": {
                    "statuses": [
                        {"filled": dict(oid=81, avgPx="1999", totalSz="0.0099")}
                    ]
                }
            },
        }
    }
    post(owner, "chat/approve", **decision)
    assert owner.post(P + "chat/approve", json=decision).status_code == 409
    assert len(sent) == 1 and not calls
    (trade,) = op(owner)["trades"]
    assert trade["id"] == card["id"] and trade["state"] == "filled"
