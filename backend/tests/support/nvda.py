"""Synthetic builder perp for conditional contract scenarios."""

from app.market import markets

QUESTION = "英伟达到200就买一张合约 五倍杠杆"
COIN = "xyz:NVDA"
LEVERAGE = dict(kind="leverage", symbol=COIN, leverage=5, cross=False)
INFERRED = dict(
    kind="alert",
    symbol=COIN,
    direction="above",
    threshold=200,
    side="buy",
    usd=200,
    lasts="7d",
)


def configure(signed_exchange, monkeypatch):
    _, _, info, sent = signed_exchange
    rows = markets.directory()
    row = dict(rows[0], coin=COIN, base="NVDA", dex="xyz", szDecimals=3)
    monkeypatch.setattr(markets, "directory", lambda: rows + [row])
    info["allMids"][COIN] = "195"
    info[("meta", "xyz")] = {"universe": [{"name": COIN, "szDecimals": 3}]}
    info["perpDexs"] = [None, {"name": "xyz"}]
    info["replies"] = {
        "updateLeverage": {"status": "ok", "response": {"type": "default"}}
    }
    return sent


DETAILS = (
    "Hyperliquid Testnet xyz:NVDA 永续，1张就是实际数量1 NVDA，"
    "中间价涨到或高于200美元，逐仓5倍，有效24小时，每60秒检查一次，只触发一次"
)
CONTRACT = dict(
    kind="alert",
    symbol=COIN,
    side="buy",
    threshold=200,
    direction="above",
    basis="price",
    interval=60,
    lasts="24h",
    quantity="1",
    leverage=5,
    cross=False,
)
