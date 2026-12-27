"""Read-only UTC-open scenario. No access to orders, approvals or account positions."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.contracts import Strict, reduce_only
from app.errors import Invalid, Unavailable
from app.market import market_data, markets

STEP = markets.INTERVALS["4h"] * 1000
DAYS = 30


class Entry(Strict):
    date: str
    price: str
    close: str
    net: str | None


class Replay(Strict):
    source: str
    start: str
    end: str
    validDays: int
    missingDays: int
    hits: int
    net: str | None
    entries: list[Entry]
    assumption: str


def history(symbol, start, end):
    """Six candles per UTC day, 180 in one request. Reject duplicate slots."""
    coin = markets.lookup(symbol)["coin"]
    rows = markets.call(
        "candleSnapshot",
        req=dict(coin=coin, interval="4h", startTime=start, endTime=end - 1),
    )
    if not isinstance(rows, list):
        raise Unavailable("Invalid Testnet candle response")
    slots = {}
    for row in rows:
        stamp = row.get("t") if isinstance(row, dict) else None
        if not isinstance(stamp, int) or not start <= stamp < end or stamp % STEP:
            continue
        day = datetime.fromtimestamp(stamp / 1000, UTC).date()
        raw = [row.get(k) for k in ("o", "h", "l", "c")]
        slots[stamp] = None if stamp in slots else market_data.bar(day, raw)
    return slots


def replay(job):
    spec = job["spec"]
    if job["kind"] != "alert" or spec.get("basis") != "utc_open":
        raise Invalid("Choose an alert based on the UTC open")
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=DAYS)
    first = int(start.timestamp()) * 1000
    slots = history(spec["symbol"], first, int(end.timestamp()) * 1000)
    below = spec["direction"] == "below"
    pct = Decimal(str(spec["threshold"])) / 100
    factor = 1 - pct if below else 1 + pct
    # Reducing needs a real position, so those alerts report touches only.
    side, reduce = spec.get("side"), spec.get("reduce")
    trade = side is not None and not reduce_only(side, reduce)
    total = Decimal(0)
    valid = 0
    entries = []
    for day in range(DAYS):
        bars = [slots.get(first + (day * 6 + i) * STEP) for i in range(6)]
        if not all(bars):
            continue
        valid += 1
        target = bars[0].opening * factor
        hit = next(
            (b for b in bars if (b.low <= target if below else b.high >= target)), None
        )
        if hit is None:
            continue
        # A bar that opens past the threshold fills at its open, not at the threshold.
        price = min(target, hit.opening) if below else max(target, hit.opening)
        close = bars[-1].close
        net = None
        if trade:
            if spec.get("quantity") is not None:
                pnl = Decimal(spec["quantity"]) * (close - price)
            else:
                pnl = Decimal(str(spec["usd"])) * (close - price) / price
            if side == "sell":
                pnl = -pnl
            total += pnl
            net = f"{pnl:.2f}"
        entries.append(
            Entry(
                date=str(bars[0].day),
                price=format(price.normalize(), "f"),
                close=str(close),
                net=net,
            )
        )

    return Replay(
        source=markets.SOURCE + " · 4h OHLC",
        start=str(start.date()),
        end=str(end.date() - timedelta(days=1)),
        validDays=valid,
        missingDays=DAYS - valid,
        hits=len(entries),
        net=f"{total:.2f}" if trade and valid == DAYS else None,
        entries=entries,
        assumption="Simulation only. One touch per UTC day. Incomplete days excluded. "
        + (
            (
                "Fixed contract quantity"
                if spec.get("quantity") is not None
                else "Fixed USD size"
            )
            + " at the threshold, or at a 4h open that gapped past it. "
            "Exit at the UTC close. No fees, funding or slippage."
            if trade
            else "Touches only. A reduce-only order needs a real position, so no P&L."
        ),
    )
