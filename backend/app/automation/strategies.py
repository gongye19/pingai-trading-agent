"""Forward observations, distinct from both backtests and Testnet fills."""

from contextlib import nullcontext
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

from app import public_access
from app.automation import signals, work
from app.contracts import MAX_CLOSES, Plan
from app.database import connect
from app.errors import Conflict, Invalid, NotBuilt, VenueUnsupported
from app.execution import testnet
from app.experiments.replay import decision
from app.experiments.sandbox import monty_signal
from app.market import market_data, markets

SPACING = timedelta(minutes=15)


def prepare(owner, key, capital, amount, session=None, account=None, mode=None):
    """Preview a strategy from a completed experiment with fills. A Testnet strategy
    records the account it is reviewed for; only that account may run it."""
    public_access.require_accounts()
    with connect() as db:
        row = work.item(db, owner, key)
    if (
        row["kind"] != "experiment"
        or row["state"] != "completed"
        or not row["result"]["result"]["fills"]
    ):
        raise Conflict("Complete a historical experiment with trades first")
    plan = Plan.model_validate(row["spec"] | {"capital": capital, "amount": amount})
    # A directory outage is not evidence that an instrument is unlisted.
    if mode != "simulation":
        try:
            testnet.perp(plan.symbol)
            mode = "testnet"
        except (NotBuilt, VenueUnsupported):
            if mode == "testnet":  # An explicit choice is never downgraded.
                raise
            mode = "simulation"
    spec = plan.model_dump() | {"executionMode": mode}
    if mode == "testnet":
        low, high = testnet.MIN_ORDER_USD, testnet.MAX_ORDER_USD
        if not low <= plan.amount <= high:
            raise Invalid(
                f"Hyperliquid Testnet orders must be between {low} and {high} USD "
                "each. Change the amount per trade."
            )
        # None: previewed without a bound account, so it only observes.
        spec["account"] = account and account.lower()
        spec.update(testnet.review_authority(owner, account))
    return work.add(owner, "strategy", spec, session or row["session_id"], key)


def evaluate(job):
    spec = job["spec"].copy()
    mode = spec.pop("executionMode", None)
    spec.pop("account", None)  # Checked when an order is prepared, not here.
    spec.pop("agentId", None)
    p = Plan.model_validate(spec)
    # A failed run keeps the stored ledger. Never age lots or log fills in place.
    r = deepcopy(job["result"])
    last = r.get("last", "")
    # Hyperliquid marks refresh independently of the daily decision clock.
    live = None if mode == "simulation" else markets.venue(p.symbol)
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    fresh = live is not None and r.get("through") == yesterday.isoformat()
    data = None if fresh else market_data.series(p.symbol, p.source, p.missing)
    bars = data.bars if data else []
    if data and len(bars) < MAX_CLOSES + 1:
        raise market_data.MissingData()
    zone = ZoneInfo(data.zone if data else "UTC")
    since = datetime.fromisoformat(r["activeSince"]).astimezone(zone).date()
    if bars:
        r["through"] = bars[-1].day.isoformat()
    lots = r.get("lots", [])
    cash = D(r.get("cash", str(p.capital)))
    amount = D(str(p.amount))
    notices = []
    changes = r.get("changes", [])
    short = p.side == "short"
    entry_side, exit_side = ("sell", "buy") if short else ("buy", "sell")

    def worth(lot, price):
        qty = D(lot["quantity"])
        # Older lots predate shorts and carry no entry price; they are longs.
        return qty * (2 * D(lot["price"]) - price) if short else qty * price

    with monty_signal(p) if p.mode == "python" else nullcontext() as custom:
        for i, b in enumerate(bars):
            day = b.day.isoformat()
            if day <= last or b.day < since:
                continue
            if i < MAX_CLOSES:
                raise market_data.MissingData()
            for lot in lots:
                if lot["day"] != day:
                    lot["age"] += 1
                if lot["age"] >= p.hold:
                    cash += worth(lot, b.opening)
                    changes.append(
                        {"day": day, "side": exit_side, "price": str(b.opening)}
                    )
            lots = [x for x in lots if x["age"] < p.hold]
            # Only a previous completed close can cause a next-open forward fill.
            if (
                r.get("pending")
                and r.get("last") == bars[i - 1].day.isoformat()
                and cash >= amount
            ):
                cash -= amount
                lots.append(
                    {
                        "quantity": str(amount / b.opening),
                        "price": str(b.opening),
                        "day": day,
                        "age": 0,
                    }
                )
                changes.append(
                    {"day": day, "side": entry_side, "price": str(b.opening)}
                )
            hit = decision(p, bars, i, custom)
            r["pending"] = hit and (
                not p.crossing or not decision(p, bars, i - 1, custom)
            )
            r["last"] = day
            r["exitDue"] = any(x["age"] + 1 == p.hold for x in lots)
            r["canEnter"] = r["pending"] and (
                cash + sum(worth(x, b.close) for x in lots if x["age"] + 1 == p.hold)
                >= amount
            )
            if r["canEnter"]:
                notices.append(f"{day} · {'short' if short else 'buy'}")
            if r["exitDue"]:
                notices.append(f"{day} · exit")
    price, source = (
        signals.quote(p.symbol) if live else (str(bars[-1].close), data.source)
    )
    qty = sum((D(x["quantity"]) for x in lots), D(0))
    net = cash + sum((worth(x, D(price)) for x in lots), D(0)) - D(str(p.capital))
    points = r.get("points", [])
    now = datetime.now(UTC)
    # Crypto marks refresh every 15 seconds. Keep one point per 15 minutes plus
    # the live mark so 500 points span days rather than two hours.
    if len(points) > 1 and now - datetime.fromisoformat(points[-2][0]) < SPACING:
        points.pop()
    points.append([now.isoformat(), float(net)])
    r.update(
        cash=str(cash),
        lots=lots,
        quantity=str(qty),
        price=price,
        source=source,
        net=str(net),
        points=points[-500:],
        changes=changes[-100:],
    )
    return (
        r,
        (p.symbol + " · " + ", ".join(notices) if notices else None),
        dict(net=str(net), price=price),
    )
