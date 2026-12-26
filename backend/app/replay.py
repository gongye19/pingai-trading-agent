"""One daily, long-only ledger for both experiment modes. No exchange connectivity."""

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from threading import Event
from zoneinfo import ZoneInfo

import httpx

from .contracts import CRYPTO, Plan
from .sandbox import evaluator


class MissingData(ValueError):
    pass


@dataclass(frozen=True)
class Bar:
    day: date
    opening: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


def history(symbol: str) -> list[Bar]:
    coin = symbol in CRYPTO
    ticker = symbol + "-USD" if coin else symbol
    zone = ZoneInfo("UTC" if coin else "America/New_York")
    today = datetime.now(zone).date()
    try:
        response = httpx.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/" + ticker,
            params={"range": "5y", "interval": "1d"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=12,
        )
        response.raise_for_status()
        data = response.json()["chart"]["result"][0]
        if (
            data["meta"]["symbol"].upper() != ticker
            or data["meta"]["currency"] != "USD"
        ):
            raise MissingData()
        values = data["indicators"]["quote"][0]
        bars = []
        for i, ts in enumerate(data["timestamp"]):
            day = datetime.fromtimestamp(ts, zone).date()
            if day >= today or day < today - timedelta(days=1300):
                continue
            row = [values[k][i] for k in ("open", "high", "low", "close")]
            if None in row:
                raise MissingData()
            o, h, low, c = map(lambda x: Decimal(str(x)), row)
            if not (0 < low <= min(o, c) <= max(o, c) <= h) or (
                bars and day <= bars[-1].day
            ):
                raise MissingData()
            bars.append(Bar(day, o, h, low, c))
        if not bars or (today - bars[-1].day).days > (2 if coin else 6):
            raise MissingData()
        return bars
    except (
        httpx.HTTPError,
        LookupError,
        TypeError,
        ArithmeticError,
        ValueError,
    ) as exc:
        raise MissingData("Historical data unavailable or incomplete") from exc


def decision(plan, bars, i, custom):
    if custom is not None:
        return custom([float(b.close) for b in bars[max(0, i - 99) : i + 1]])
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
    for i, b in enumerate(bars):
        if b.day < start:
            continue
        day = (b.day - start).days + 1
        trades = []
        while lots and i - lots[0][0] >= plan.hold:
            _, entry, qty = lots.pop(0)
            proceeds = qty * b.opening
            cash += proceeds
            sale = dict(
                entryDay=entry,
                quantity=float(qty),
                price=float(b.opening),
                amount=float(proceeds),
            )
            sales.append(dict(day=day, **sale))
            trades.append(dict(side="sell", **sale))
        if pending and cash >= amount:
            cash -= amount
            qty = amount / b.opening
            lots.append((i, day, qty))
            buys.append(dict(day=day, price=float(b.opening), amount=float(amount)))
            trades.append(
                dict(
                    side="buy",
                    entryDay=day,
                    price=float(b.opening),
                    quantity=float(qty),
                    amount=float(amount),
                )
            )
        elif pending:
            skipped += 1
        pending = hits[i] and (not plan.crossing or not hits[i - 1])
        equity = cash + sum(q * b.close for _, _, q in lots)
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


def replay(plan: Plan, bars: list[Bar], stop: Event):
    if not bars:
        raise MissingData()
    start = bars[-1].day - timedelta(days=plan.days - 1)
    first = next(i for i, b in enumerate(bars) if b.day >= start)
    if first < (100 if plan.mode == "python" else 21):
        raise MissingData("Insufficient warmup")
    if any(
        (b.day - a.day).days > (1 if plan.symbol in CRYPTO else 6)
        for a, b in pairwise(bars[max(0, first - 100) :])
    ):
        raise MissingData("Gaps in price series")
    hits = {}
    deadline = time.monotonic() + 20
    with evaluator(plan) as custom:
        for i in range(first - 1, len(bars)):
            if stop.is_set() or time.monotonic() > deadline:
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
