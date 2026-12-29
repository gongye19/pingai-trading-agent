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


# What the interpreter reads from each message: only the user's own words.
NVDA = [dict(ticker=COIN, quote="英伟达")]
QUESTION_READ = dict(
    act="new",
    task="tracking",
    terms=dict(
        symbols=NVDA,
        trigger=dict(price=200, quote="到200"),
        trade=dict(side="buy", quote="买"),
        amount=dict(value=1, unit="contracts", quote="一张合约"),
        leverage=dict(times=5, quote="五倍杠杆"),
    ),
)
DETAILS_READ = dict(
    act="update",
    task="tracking",
    terms=dict(
        symbols=[dict(ticker=COIN, quote="xyz:NVDA")],
        trigger=dict(
            price=200,
            direction="above",
            direction_quote="涨到或高于200美元",
            quote="涨到或高于200美元",
        ),
        amount=dict(value=1, unit="quantity", quote="实际数量1 NVDA"),
        leverage=dict(times=5, quote="5倍"),
        margin=dict(mode="isolated", quote="逐仓"),
        lasts=dict(period="24h", quote="有效24小时"),
        cadence=dict(seconds=60, quote="每60秒"),
    ),
)
READINGS = {QUESTION: QUESTION_READ, DETAILS: DETAILS_READ}
