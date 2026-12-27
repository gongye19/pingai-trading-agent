"""Read the current account's strategy receipts, without model or venue calls."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.automation import work
from app.database import connect
from app.errors import Conflict
from app.execution import orders

Side = Literal["buy", "sell"]


class Ticket(BaseModel):
    created: datetime
    side: Side
    state: str
    oid: str | None
    quantity: Decimal | None
    average: Decimal | None


class Fill(BaseModel):
    time: int
    side: Side
    price: Decimal
    size: Decimal
    oid: str
    # Totals after this fill, so bars can be valued even when entry predates them.
    cash: Decimal = Decimal(0)
    quantity: Decimal = Decimal(0)


class Ledger(BaseModel):
    id: UUID
    address: str
    symbol: str
    orders: list[Ticket]
    fills: list[Fill]
    complete: bool
    asOf: datetime


def positive(value):
    n = Decimal(str(value))
    return n if n.is_finite() and n > 0 else None


def ledger(key, address, symbol, rows):
    result = Ledger(
        id=key,
        address=address,
        symbol=symbol,
        orders=[],
        fills=[],
        complete=True,
        asOf=datetime.now(UTC),
    )
    seen = set()
    for row in rows:
        d, r = row["draft"], row["receipt"]
        if (
            d.get("action") != "order"
            or d.get("market", "perp") != "perp"
            or d.get("symbol", "").lower() != symbol.lower()
            or d.get("side") not in ("buy", "sell")
        ):
            continue
        result.symbol = d["symbol"]
        side = d["side"]
        oid = str(r["oid"]) if r.get("oid") is not None else None
        size = positive(r.get("totalSz") or 0)
        avg = positive(r.get("avgPx") or 0)
        if len(result.orders) < 30:
            result.orders.append(
                Ticket(
                    created=row["created"],
                    side=side,
                    state=row["state"],
                    oid=oid,
                    quantity=size,
                    average=avg,
                )
            )
        # Never backdate aggregate fills to request time.
        if not size:
            if row["state"] in ("filled", "partial") or r.get("fills"):
                result.complete = False
            continue
        matched = Decimal(0)
        for f in r.get("fills") or []:
            try:
                stamp = f["time"]
                qty, px = positive(f["sz"]), positive(f["px"])
                identity = (oid, f["tid"])
                if (
                    not oid
                    or str(f["oid"]) != oid
                    or f.get("coin", result.symbol) != result.symbol
                    or not isinstance(stamp, int)
                    or not 0 < stamp <= int(result.asOf.timestamp() * 1000)
                    or qty is None
                    or px is None
                    or identity in seen
                ):
                    continue
                seen.add(identity)
                result.fills.append(
                    Fill(time=stamp, side=side, price=px, size=qty, oid=oid)
                )
                matched += qty
            except (KeyError, TypeError, ArithmeticError):
                continue
        if matched != size:
            result.complete = False
    result.fills.sort(key=lambda fill: fill.time)
    cash = quantity = Decimal(0)
    for fill in result.fills:
        signed = fill.size if fill.side == "buy" else -fill.size
        cash -= signed * fill.price
        quantity += signed
        fill.cash, fill.quantity = cash, quantity
    return result


def read(owner, key):
    with connect() as db:
        job = work.item(db, owner, key, True)
        spec = job["spec"]
        if (
            job["kind"] != "strategy"
            or job["state"] != "active"
            or spec.get("executionMode") != "testnet"
            or not spec.get("account")
        ):
            raise Conflict("Expected a running Testnet strategy")
        address = orders.bound(db, owner)
        orders.reviewed_account(spec, address)
        rows = db.execute(
            """SELECT draft,receipt,state,created FROM trade_requests
            WHERE owner=%s AND address=%s AND strategy_id=%s
            ORDER BY created DESC,id DESC""",
            (owner, address, key),
        ).fetchall()
    return ledger(key, address, spec["symbol"], rows)
