"""Checks specific to a tracked perp order with exact size or explicit leverage."""

import re
from decimal import Decimal as D

from eth_account import Account
from psycopg.types.json import Jsonb

from app.contracts import reduce_only
from app.errors import SigningRequired
from app.execution.native import Refused
from app.market import hyperliquid, markets


def extended(spec):
    return any(spec.get(k) is not None for k in ("quantity", "leverage", "cross"))


def signer(cfg):
    if not cfg:
        return None
    try:
        return Account.from_key(cfg["agentKey"]).address.lower()
    except Exception:
        raise SigningRequired() from None


def market(spec):
    row = markets.lookup(spec["symbol"])
    if row["kind"] != "perp" or spec.get("market", "perp") != "perp":
        raise Refused("Tracking orders require an exact Testnet perpetual")
    leverage, cross = spec.get("leverage"), spec.get("cross")
    if leverage is not None or cross is not None:
        if (
            type(leverage) is not int
            or not 1 <= leverage <= 50
            or type(cross) is not bool
        ):
            raise Refused("Specify leverage and cross or isolated margin together")
        if not row.get("maxLeverage") or leverage > row["maxLeverage"]:
            raise Refused("Above this perpetual's leverage limit")
    if row["isolatedOnly"] and cross is not False:
        raise Refused("This perpetual requires explicit isolated margin")
    if spec.get("szDecimals", row["szDecimals"]) != row["szDecimals"]:
        raise Refused("Testnet contract precision changed. Review again")
    return row


def size(value, digits):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[0-9]{1,18}(?:\.[0-9]{1,18})?", value)
        or D(value) <= 0
        or D(value).quantize(D(10) ** -digits) != D(value)
        or D(str(float(value))) != D(value)
    ):
        raise Refused("Invalid contract quantity or size precision")
    return D(value)


def cap(cfg):
    limit = markets.number((cfg or {}).get("maxOrderUsd", 100))
    if not limit or limit < 0:
        raise Refused("Invalid Testnet order cap")
    return limit


def review(spec, row, cfg, minimum, maximum):
    qty, usd = spec.get("quantity"), spec.get("usd")
    if (qty is None) == (usd is None) or spec.get("side") not in ("buy", "sell"):
        raise Refused("Choose a side and exactly one of USD or contract quantity")
    reduce = reduce_only(spec["side"], spec.get("reduce"))
    if reduce and spec.get("leverage") is not None:
        raise Refused("Cannot change leverage on a reduce-only order")
    if qty is not None:
        price = (
            D(str(spec["threshold"]))
            if spec.get("basis", "price") == "price"
            else markets.mid(row)
        )
        notional = size(qty, row["szDecimals"]) * price
        if spec["side"] == "buy":
            notional *= D("1.005")
    else:
        notional = markets.number(usd)
    if not notional or not minimum <= notional <= maximum:
        raise Refused("Outside Testnet order limits at the reference price")
    if not reduce and notional > cap(cfg):
        raise Refused(f"Above Testnet order cap ({cap(cfg)} USD) before leverage")


def check_exposure(address, draft, size, scope):
    if size and not draft["reduceOnly"]:
        raise Refused("Existing position conflicts with the tracked order")
    orders = hyperliquid.info("openOrders", user=address, **scope)
    if any(order["coin"] == draft["symbol"] for order in orders):
        raise Refused("Existing open order conflicts with the tracked order")


def matches(address, draft):
    """activeAssetData uses the complete HIP-3 coin name, not the base ticker."""
    coin = draft["symbol"]
    data = hyperliquid.info("activeAssetData", user=address, coin=coin)
    if (
        data.get("coin", coin) != coin
        or data.get("user", address).lower() != address.lower()
    ):
        raise Refused("Testnet leverage snapshot belongs to another market or user")
    leverage = data["leverage"]
    if (
        leverage.get("type") not in ("isolated", "cross")
        or type(leverage.get("value")) is not int
        or leverage["value"] <= 0
    ):
        raise Refused("Could not verify Testnet margin mode")
    if (
        leverage["value"] != draft["leverage"]
        or (leverage["type"] == "cross") != draft["cross"]
    ):
        return False
    idx = 0 if draft["side"] == "buy" else 1
    if "maxTradeSzs" in data and D(data["maxTradeSzs"][idx]) < D(draft["quantity"]):
        raise Refused("Insufficient Testnet trading capacity")
    return True


def in_flight(db, row):
    """Work this app started that openOrders cannot show. A tracked order must not
    change leverage underneath it. Expired unknown orders can no longer arrive."""
    symbol = row["draft"]["symbol"]
    return db.execute(
        """SELECT 1 FROM trade_requests WHERE owner=%s AND address=%s AND id<>%s
        AND draft->>'symbol'=%s AND (receipt->>'orderSent') IS DISTINCT FROM 'false'
        AND (state IN ('submitting','twap_active')
             OR (state='unknown' AND expires>now())
             OR (state='unknown' AND draft->>'action'='twap'
                 AND created>now()-make_interval(mins => (draft->>'minutes')::int)))
        UNION ALL SELECT 1 FROM advanced_orders WHERE owner=%s AND address=%s
        AND state IN ('active','executing') AND expires>now() AND spec->'legs' @> %s
        LIMIT 1""",
        (
            row["owner"],
            row["address"],
            row["id"],
            symbol,
            row["owner"],
            row["address"],
            Jsonb([{"symbol": symbol}]),
        ),
    ).fetchone()


def before_order(row):
    """The order is sent only after a leverage checkpoint is stored, so a request
    without one never reached the order step."""
    return bool(
        row["draft"].get("tracking")
        and "leverage" in row["draft"]
        and not row["receipt"].get("leverageStatus")
    )


def no_order(change):
    return {
        "orderSent": False,
        "leverageStatus": change,
        "reason": f"Leverage update {change}. No order sent. Check settings.",
    }


def with_leverage(status, receipt, saved):
    """Keep the leverage outcome on every later receipt. Repeated polls must return
    an identical receipt, or each one would record another event."""
    change = saved.get("leverageStatus")
    if not change:
        return receipt
    receipt = receipt | {"leverageStatus": change}
    note = "Leverage update acknowledged. Verify settings. "
    if change == "acknowledged" and status in ("rejected", "unknown", "cancelled"):
        reason = receipt.get("reason") or f"Order {status}."
        receipt["reason"] = note + reason.removeprefix(note)
    return receipt
