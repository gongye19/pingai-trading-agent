"""One daily ledger, long or short, for both experiment modes. No exchange access.

A short reserves its amount as margin at entry and returns it with the price move at
exit, so long and short results read the same way: net change in cash.
"""

import hashlib
import json
import time
from contextlib import nullcontext
from datetime import timedelta
from decimal import Decimal
from itertools import pairwise

from app.contracts import MAX_CLOSES, Plan
from app.experiments.sandbox import monty_signal
from app.market.market_data import Bar, MissingData


def decision(plan, bars, i, custom):
    if custom is not None:
        return custom(
            [float(b.close) for b in bars[max(0, i + 1 - MAX_CLOSES) : i + 1]]
        )
    if plan.basis == "Previous close":
        ref = bars[i - 1].close
    elif plan.basis == "Session open":
        ref = bars[i].opening
    elif plan.basis == "5 sessions ago":
        ref = bars[i - 5].close
    else:
        ref = max(b.close for b in bars[i - 19 : i + 1])
    change = (bars[i].close - ref) * 100
    threshold = Decimal(str(plan.pct)) * ref
    return change <= -threshold if plan.direction == "drops" else change >= threshold


def value(lot, price, short):
    """What closing a lot at this price returns to cash."""
    qty, entry = lot[2], lot[3]
    return qty * (2 * entry - price) if short else qty * price


def ledger(plan, bars, hits, days):
    start = bars[-1].day - timedelta(days=days - 1)
    cash = peak = Decimal(str(plan.capital))
    amount = Decimal(str(plan.amount))
    lots = []
    points = [0.0]
    buys = []
    sales = []
    candles = []
    drawdown = Decimal(0)
    skipped = 0
    pending = False
    short = plan.side == "short"
    entry_side, exit_side = ("sell", "buy") if short else ("buy", "sell")
    for i, b in enumerate(bars):
        if b.day < start:
            continue
        day = (b.day - start).days + 1
        trades = []
        while lots and i - lots[0][0] >= plan.hold:
            lot = lots.pop(0)
            _, entry, qty, _ = lot
            proceeds = value(lot, b.opening, short)
            cash += proceeds
            sale = dict(
                entryDay=entry,
                quantity=float(qty),
                price=float(b.opening),
                amount=float(proceeds),
            )
            sales.append(dict(day=day, **sale))
            trades.append(dict(side=exit_side, **sale))
        if pending and cash >= amount:
            cash -= amount
            qty = amount / b.opening
            lots.append((i, day, qty, b.opening))
            buys.append(dict(day=day, price=float(b.opening), amount=float(amount)))
            trades.append(
                dict(
                    side=entry_side,
                    entryDay=day,
                    price=float(b.opening),
                    quantity=float(qty),
                    amount=float(amount),
                )
            )
        elif pending:
            skipped += 1
        pending = hits[i] and (not plan.crossing or not hits[i - 1])
        equity = cash + sum(value(lot, b.close, short) for lot in lots)
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak - equity) * 100 / peak)
        points.append(float(equity - Decimal(str(plan.capital))))
        candles.append(
            dict(
                day=day,
                date=b.day.isoformat(),
                open=float(b.opening),
                high=float(b.high),
                low=float(b.low),
                close=float(b.close),
                trades=trades,
            )
        )
    return dict(
        net=points[-1],
        points=points,
        fills=buys,
        sales=sales,
        drawdown=float(drawdown),
        skipped=skipped,
        exits=len(sales),
        open=len(lots),
        pending=pending,
        candles=candles,
    )


def replay(plan: Plan, bars: list[Bar]):
    if not bars:
        raise MissingData()
    # Evaluate both ledgers from the earlier start, with one shared warmup.
    start = bars[-1].day - timedelta(days=max(plan.days, 30) - 1)
    first = next(i for i, b in enumerate(bars) if b.day >= start)
    # Include the previous day's signal for crossing-only entries.
    warmup = MAX_CLOSES if plan.mode == "python" else 21
    if first < warmup:
        raise MissingData("Insufficient warmup")
    window = bars[max(0, first - MAX_CLOSES) :]
    # Weekend bars mean the market trades daily. Skip-mode plans accepted dropped days.
    allowed = 1 if any(b.day.weekday() >= 5 for b in window) else 6
    if plan.missing == "fail" and any(
        (b.day - a.day).days > allowed for a, b in pairwise(window)
    ):
        raise MissingData("Gaps in price series. Choose missing='skip' to accept them.")
    hits = {}
    deadline = time.monotonic() + 20
    runtime = monty_signal(plan) if plan.mode == "python" else nullcontext()
    with runtime as custom:
        for i in range(first - 1, len(bars)):
            if time.monotonic() > deadline:
                raise TimeoutError()
            hits[i] = decision(plan, bars, i, custom)
    snapshot = hashlib.sha256(
        json.dumps([vars(b) for b in bars], default=str).encode()
    ).hexdigest()
    return {
        "snapshot": snapshot,
        "result": ledger(plan, bars, hits, plan.days),
        "recent": ledger(plan, bars, hits, 30) if plan.days != 30 else None,
    }
