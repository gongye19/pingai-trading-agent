"""Bounded Testnet advanced orders: identical rules for preview and worker."""

from datetime import UTC, datetime
from decimal import ROUND_DOWN
from decimal import Decimal as D
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, PlainSerializer, model_validator

from app.contracts import Action, Strict, Symbol
from app.errors import Invalid, Unavailable
from app.execution import orders, testnet
from app.market import hyperliquid, markets

Price = Annotated[
    D,
    Field(gt=0, le=10**9, decimal_places=8, max_digits=15),
    PlainSerializer(float, when_used="json"),
]
Amount = Annotated[
    D, Field(ge=11, le=100, decimal_places=2), PlainSerializer(float, when_used="json")
]
Address = Annotated[str, Field(pattern=r"^0x[0-9a-fA-F]{40}$")]


class Leg(Strict):
    symbol: Symbol
    side: Literal["buy", "sell"]
    usd: Amount
    reduce: bool = Field(strict=True)


class Condition(Strict):
    symbol: Symbol
    direction: Literal["above", "below"]
    price: Price


class Spec(Strict):
    kind: Literal["iceberg", "trailing", "multi_leg", "conditional", "copy"]
    durationMinutes: int = Field(ge=5, le=1440, strict=True)
    legs: list[Leg] = Field(min_length=1, max_length=5)
    count: int | None = Field(default=None, ge=1, le=10, strict=True)
    intervalSeconds: int | None = Field(default=None, ge=10, le=3600, strict=True)
    limit: Price | None = None
    trailPct: Annotated[D, PlainSerializer(float, when_used="json")] | None = Field(
        default=None, ge=D("0.1"), le=50, decimal_places=2
    )
    conditions: list[Condition] | None = Field(default=None, min_length=2, max_length=5)
    leader: Address | None = None

    @property
    def total(self):
        return self.count or len(self.legs)

    @property
    def budget(self):
        return sum(x.usd for x in self.legs) * (self.count or 1)

    @model_validator(mode="after")
    def bounds(self) -> Self:
        required = {
            "iceberg": {"count", "intervalSeconds", "limit"},
            "multi_leg": set(),
            "trailing": {"trailPct"},
            "copy": {"leader", "count"},
            "conditional": {"conditions"},
        }
        supplied = {
            k for k in set.union(*required.values()) if getattr(self, k) is not None
        }
        if supplied != required[self.kind]:
            raise ValueError("Specify exactly the settings for this order type")
        if (self.kind == "multi_leg") != (len(self.legs) > 1):
            raise ValueError("Use multiple legs only for a multi-leg plan")
        if self.kind == "iceberg" and (
            self.count < 2
            or self.intervalSeconds * (self.count - 1) >= self.durationMinutes * 60
        ):
            raise ValueError("Allow time for at least two slices before expiry")
        if self.kind == "trailing" and not self.legs[0].reduce:
            raise ValueError("Trailing stops must reduce an existing position")
        if self.kind == "copy" and self.legs[0].reduce:
            raise ValueError("Follow new entries only")
        if self.budget > 1000:
            raise ValueError("Maximum Testnet plan budget is 1000 USD")
        return self


class Preview(Spec):
    address: Address
    agentId: UUID | None


class Decision(Strict):
    id: UUID
    revision: int = Field(ge=1, strict=True)


class Plan(Strict):
    id: UUID
    revision: int
    state: Literal[
        "review", "active", "executing", "completed", "stopped", "cancelled", "expired"
    ]
    address: str
    agentId: UUID | None
    spec: Spec
    budgetUsd: str
    completed: int
    total: int
    expiresAt: datetime
    reason: str | None
    anchor: str | None
    tradeIds: list[UUID]


def public(row):
    spec = Spec.model_validate(row["spec"])
    expired = row["state"] in ("active", "review") and row["expires"] <= datetime.now(
        UTC
    )
    return Plan(
        id=row["id"],
        revision=row["revision"],
        state="expired" if expired else row["state"],
        address=row["address"],
        agentId=row["agent_id"],
        spec=spec,
        budgetUsd=f"{spec.budget:.2f}",
        completed=row["completed"],
        total=spec.total,
        expiresAt=row["expires"],
        reason=row["reason"],
        anchor=str(row["anchor"]) if row["anchor"] else None,
        tradeIds=row["trades"],
    )


def validate_markets(spec):
    for part in [*spec.legs, *(spec.conditions or [])]:
        if testnet.perp(part.symbol)["coin"] != part.symbol:
            raise Invalid("Use the exact listed Testnet coin")
    if spec.leader and spec.leader.lower() in (spec.address.lower(), "0x" + "0" * 40):
        raise Invalid("Use a different public Testnet address")
    if spec.limit:
        # A fixed price must pass tick size, min notional and size precision.
        leg = spec.legs[0]
        testnet.build_order(
            leg.symbol, leg.side, leg.usd, limit=spec.limit, reduce=leg.reduce
        )


def trailing_price(address, leg):
    market = testnet.perp(leg.symbol)
    size = testnet.position(address, leg.symbol, testnet.dex_of(market))
    if not size or (size > 0) != (leg.side == "sell"):
        raise Invalid("Trailing stop requires a matching open position")
    return markets.mid(market)


def conditions_met(conditions):
    # Sample each dex only once; a pair of different ticks cannot satisfy a band.
    snapshots = {}
    for check in conditions:
        dex = testnet.dex_of(testnet.perp(check.symbol))
        if dex not in snapshots:
            snapshots[dex] = hyperliquid.info("allMids", **testnet.scope(dex))
        price = markets.number(snapshots[dex].get(check.symbol))
        if not price or price <= 0:
            raise Unavailable("Testnet price missing")
        if (
            check.direction == "above"
            and price < check.price
            or (check.direction == "below" and price > check.price)
        ):
            return False
    return True


def new_entry(row, spec, leg):
    """One order per newly observed leader entry, even across fragmented fills."""
    now = int(datetime.now(UTC).timestamp() * 1000)
    start = max(int(row["started"].timestamp() * 1000) + 1, now - 60_000)
    if start > now:
        return None
    fills = hyperliquid.info(
        "userFillsByTime",
        user=spec.leader.lower(),
        startTime=start,
        endTime=now,
        aggregateByTime=False,
    )
    if not isinstance(fills, list) or len(fills) >= 2000:
        raise Unavailable("Incomplete leader fill history")
    side, direction = ("B", "Open Long") if leg.side == "buy" else ("A", "Open Short")
    for fill in sorted(fills, key=lambda f: f["time"]):
        if (
            fill["coin"] == leg.symbol
            and fill["side"] == side
            and fill["dir"] == direction
            and start <= fill["time"] <= now
            and int(fill["oid"]) > 0
            and str(fill["oid"]) not in row["copied"]
            and not fill.get("liquidation")
            and D(fill["sz"]) > 0
        ):
            return str(fill["oid"])
    return None


def evaluate(row, spec):
    """Produce at most one child. Track the watermark even on a non-triggering tick."""
    leg = spec.legs[row["completed"] if spec.kind == "multi_leg" else 0]
    anchor = row["anchor"]
    copied = None
    if spec.kind == "conditional" and not conditions_met(spec.conditions):
        return None, anchor, None
    if spec.kind == "trailing":
        price = trailing_price(row["address"], leg)
        sell = leg.side == "sell"
        anchor = max(price, anchor) if sell else min(price, anchor)
        move = anchor - price if sell else price - anchor
        if move * 100 < anchor * spec.trailPct:
            return None, anchor, None
    if spec.kind == "copy":
        copied = new_entry(row, spec, leg)
        if not copied:
            return None, anchor, None
    action = Action(
        kind="order",
        symbol=leg.symbol,
        side=leg.side,
        usd=leg.usd,
        reduce=leg.reduce,
        limit=spec.limit,
    )
    draft = orders.draft_for(row["address"], action)
    if spec.kind == "iceberg":
        mid = D(draft["mid"])
        if (leg.side == "buy" and mid > spec.limit) or (
            leg.side == "sell" and mid < spec.limit
        ):
            return None, anchor, None
        if D(draft["price"]) != spec.limit:
            raise Invalid("Incorrect iceberg slice price")
        # A partial slice must not leave an untracked order on the book.
        draft["tif"] = "Ioc"
    # A low sell limit must not size an arbitrarily large short at the live mid.
    # Cap the quantity at both marks, rounding down to the venue's size tick.
    reference = max(D(draft["mid"]), D(draft["price"]))
    if D(draft["quantity"]) * reference > leg.usd:
        tick = D(10) ** -testnet.perp(leg.symbol)["szDecimals"]
        size = (leg.usd / reference).quantize(tick, rounding=ROUND_DOWN)
        draft["quantity"] = str(size)
        draft["notional"] = str(size * D(draft["price"]))
    if (
        not testnet.MIN_ORDER_USD <= D(draft["notional"]) <= leg.usd
        or draft["tif"] != "Ioc"
        or draft["side"] != leg.side
        or draft["symbol"] != leg.symbol
        or draft["reduceOnly"] != leg.reduce
    ):
        raise Invalid("Child order differs from the reviewed plan")
    if row["agent_id"]:
        draft["agentId"] = str(row["agent_id"])
    return draft, anchor, copied
