"""From backend, run PYTHONPATH=. .venv/bin/python ../scripts/public_examples.py.

Reads public Testnet candles only. No workspace, orders or model calls.
"""

import json
from pathlib import Path

from app.contracts import Plan
from app.experiments.replay import decision, replay
from app.market.market_data import history


def example(symbol, pct, hold):
    bars = history(symbol, "hyperliquid")
    plan = Plan(
        name=f"{symbol} pullback",
        symbol=symbol,
        source="hyperliquid",
        mode="dsl",
        condition=f"Close drops at least {pct}% versus the previous close",
        basis="Previous close",
        days=90,
        amount=100,
        capital=1000,
        hold=hold,
        direction="drops",
        pct=pct,
    )
    result = replay(plan, bars)["result"]
    hits = [
        i
        for i in range(len(bars) - plan.days, len(bars))
        if decision(plan, bars, i, None)
    ]
    # A next-day observation requires a completed next close.
    observed = [i for i in hits if i + 1 < len(bars)]
    last = hits[-1]
    return dict(
        symbol=symbol,
        pct=pct,
        hold=hold,
        start=result["candles"][0]["date"],
        end=bars[-1].day.isoformat(),
        signal=bars[last].day.isoformat(),
        change=round(float(100 * (bars[last].close / bars[last - 1].close - 1)), 2),
        observed=len(observed),
        rebounds=sum(bars[i + 1].close > bars[i].close for i in observed),
        net=round(result["net"], 2),
        drawdown=round(result["drawdown"], 2),
        entries=len(result["fills"]),
        exits=result["exits"],
        points=[round(n, 2) for n in result["points"]],
    )


if __name__ == "__main__":
    examples = [
        example(*args)
        for args in [("BTC", 2, 3), ("ETH", 3, 5), ("SOL", 4, 2), ("AVAX", 4, 4)]
    ]
    path = Path(__file__).resolve().parents[1] / "frontend/lib/market-examples.json"
    path.write_text(json.dumps(examples, indent=2) + "\n")
