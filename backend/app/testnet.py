"""Hyperliquid Testnet perps, main and builder-deployed. No mainnet or free signing.

A person approves every request, or approved the tracked task or strategy that placed
it. Spot, isolated-only markets and fund transfers are not built.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from uuid import UUID

import httpx
from eth_account import Account
from hyperliquid.exchange import Exchange
from hyperliquid.utils.constants import TESTNET_API_URL
from hyperliquid.utils.types import Cloid

from . import markets
from .contracts import reduce_only as should_reduce
from .database import ROOT
from .errors import Invalid, NotBuilt

D = Decimal


# Hyperliquid's order value range, enforced on every built order.
MIN_ORDER_USD, MAX_ORDER_USD = 10, 1000


class Refused(Invalid):
    """An actionable check failed before submission."""


def info(kind, **params):
    response = httpx.post(
        TESTNET_API_URL + "/info",
        json={"type": kind, **params},
        timeout=7,
        follow_redirects=False,
    )
    response.raise_for_status()
    return response.json()


def perp(symbol):
    """The live perp for an exact coin; venue gaps and product gaps stay distinct."""
    row = markets.lookup(symbol)
    if row["kind"] != "perp":
        raise NotBuilt("Spot orders are not implemented yet")
    if row["isolatedOnly"]:
        raise NotBuilt(f"{row['coin']} is isolated-margin only, not implemented yet")
    return row


def scope(dex):
    return {"dex": dex} if dex else {}


def midpoint(symbol):
    return markets.mid(perp(symbol))


def account(address):
    names = ("clearinghouseState", "openOrders", "userFills", "historicalOrders")
    with ThreadPoolExecutor(max_workers=4) as pool:
        state, orders, fills, history = pool.map(
            lambda name: info(name, user=address), names
        )
    # Builder-deployed dexes keep separate margin; read those this wallet traded.
    dexes = sorted({f["coin"].split(":")[0] for f in fills if ":" in f["coin"]})[:4]
    extra = ([], [])
    for dex in dexes:
        extra[0].extend(
            v["position"]
            for v in info("clearinghouseState", user=address, dex=dex)["assetPositions"]
        )
        extra[1].extend(info("openOrders", user=address, dex=dex))
    return dict(
        address=address,
        network="testnet",
        asOf=int(time.time() * 1000),
        equity=state["marginSummary"]["accountValue"],
        margin=state["marginSummary"]["totalMarginUsed"],
        available=state["withdrawable"],
        positions=[v["position"] for v in state["assetPositions"]] + extra[0],
        orders=orders + extra[1],
        fills=fills[:100],
        history=history[:100],
    )


def credentials(owner, address):
    # A read-only address entered in the browser never grants signing authority.
    path = ROOT / ".local/testnet.json"
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            return None
        config = json.loads(path.read_text()).get(str(owner), {})
        if (
            config.get("enabled") is True
            and config.get("address", "").lower() == address.lower()
            and config.get("agentKey")
        ):
            return config
    except (OSError, ValueError, AttributeError):
        return None
    return None


def dex_of(row):
    return "" if row["dex"] == "main" else row["dex"]


def rounded(px, digits, buy):
    """Hyperliquid price precision: 5 significant figures, 6 - szDecimals places."""
    tick = D(10) ** -max(0, min(6 - digits, 4 - px.adjusted()))
    return px.quantize(tick, rounding=ROUND_DOWN if buy else ROUND_UP)


def position(address, coin, dex=""):
    state = info("clearinghouseState", user=address, **scope(dex))
    pos = next(
        (
            v["position"]
            for v in state["assetPositions"]
            if v["position"]["coin"] == coin
        ),
        None,
    )
    return D(pos["szi"]) if pos else D(0)


def build_order(symbol, side, usd, limit=None, exit_quantity=None, reduce=None):
    if side not in {"buy", "sell"}:
        raise Refused("Side must be buy or sell")
    row = perp(symbol)
    mid = markets.mid(row)
    digits = row["szDecimals"]
    buy = side == "buy"
    reduce_only = should_reduce(side, reduce)
    px = D(str(limit)) if limit else mid * (D("1.005") if buy else D("0.995"))
    price = rounded(px, digits, buy)
    if not price.is_finite() or price <= 0 or (limit and price != px):
        raise Refused("Invalid limit price or tick size")
    quantity = (D(str(usd)) / price).quantize(D(10) ** -digits, rounding=ROUND_DOWN)
    if exit_quantity is not None:
        if not reduce_only or exit_quantity.quantize(D(10) ** -digits) != exit_quantity:
            raise Refused("Invalid exit quantity")
        quantity = exit_quantity
    notional = quantity * price
    if notional < MIN_ORDER_USD:
        raise Refused(
            f"Rounded order is {notional:.2f} USD, below the {MIN_ORDER_USD} USD "
            "Testnet minimum. Use a larger amount."
        )
    if notional > MAX_ORDER_USD:
        raise Refused(
            f"Rounded order is {notional:.2f} USD, above the {MAX_ORDER_USD} USD "
            "Testnet maximum. Use a smaller amount."
        )
    return dict(
        action="order",
        symbol=row["coin"],
        dex=dex_of(row),
        side=side,
        quantity=str(quantity),
        price=str(price),
        mid=str(mid),
        notional=str(notional),
        tif="Gtc" if limit else "Ioc",
        reduceOnly=reduce_only,
    )


def build_close(address, symbol):
    """The whole position at market, reduce-only, with the same 0.5% price guard."""
    row = perp(symbol)
    size = position(address, row["coin"], dex_of(row))
    if not size:
        raise Refused(f"No open Testnet position in {row['coin']}")
    buy = size < 0
    mid = markets.mid(row)
    price = rounded(mid * (D("1.005") if buy else D("0.995")), row["szDecimals"], buy)
    return dict(
        action="order",
        close=True,
        symbol=row["coin"],
        dex=dex_of(row),
        side="buy" if buy else "sell",
        quantity=str(abs(size)),
        price=str(price),
        mid=str(mid),
        notional=str(abs(size) * price),
        tif="Ioc",
        reduceOnly=True,
    )


def build_tpsl(address, symbol, kind, trigger):
    row = perp(symbol)
    size = position(address, row["coin"], dex_of(row))
    if not size:
        raise Refused(f"No open Testnet position in {row['coin']} to protect")
    buy = size < 0
    mid = markets.mid(row)
    price = rounded(D(str(trigger)), row["szDecimals"], buy)
    # A long takes profit above the mark and stops out below it; a short is reversed.
    above = (kind == "tp") == (size > 0)
    if price <= mid if above else price >= mid:
        raise Refused(
            f"{'Take-profit' if kind == 'tp' else 'Stop-loss'} for this "
            f"{'long' if size > 0 else 'short'} must be "
            f"{'above' if above else 'below'} the mark {mid}"
        )
    return dict(
        action="order",
        symbol=row["coin"],
        dex=dex_of(row),
        side="buy" if buy else "sell",
        quantity=str(abs(size)),
        price=str(price),
        mid=str(mid),
        notional=str(abs(size) * price),
        trigger=str(price),
        tpsl=kind,
        tif="Trigger",
        reduceOnly=True,
    )


def open_order(address, oid, symbol=None):
    dex = symbol.split(":")[0] if symbol and ":" in symbol else ""
    order = next(
        (
            x
            for x in info("openOrders", user=address, **scope(dex))
            if str(x["oid"]) == str(oid)
        ),
        None,
    )
    if not order:
        raise Refused("No matching open Testnet order")
    return dex, order


def build_modify(address, oid, symbol=None, limit=None, usd=None):
    dex, order = open_order(address, oid, symbol)
    row = perp(order["coin"])
    digits = row["szDecimals"]
    buy = order["side"] == "B"
    px = D(str(limit)) if limit else D(order["limitPx"])
    price = rounded(px, digits, buy)
    if price != px or price <= 0:
        raise Refused("Invalid limit price or tick size")
    quantity = (
        (D(str(usd)) / price).quantize(D(10) ** -digits, rounding=ROUND_DOWN)
        if usd
        else D(order["sz"])
    )
    notional = quantity * price
    if not MIN_ORDER_USD <= notional <= MAX_ORDER_USD:
        raise Refused(
            f"Modified order must be between {MIN_ORDER_USD} and {MAX_ORDER_USD} USD"
        )
    return dict(
        action="modify",
        symbol=order["coin"],
        dex=dex,
        oid=str(oid),
        side="buy" if buy else "sell",
        quantity=str(quantity),
        price=str(price),
        mid=str(markets.mid(row)),
        notional=str(notional),
        tif="Gtc",
        reduceOnly=bool(order.get("reduceOnly", False)),
    )


def build_cancel_all(address, symbol=None):
    row = perp(symbol) if symbol else None
    dex = dex_of(row) if row else ""
    orders = [
        dict(coin=x["coin"], oid=str(x["oid"]))
        for x in info("openOrders", user=address, **scope(dex))
        if not row or x["coin"] == row["coin"]
    ][:50]
    if not orders:
        raise Refused("No open Testnet orders to cancel")
    return dict(
        action="cancel_all",
        symbol=row["coin"] if row else "",
        dex=dex,
        orders=orders,
        quantity=str(len(orders)),
    )


def build_leverage(symbol, leverage, cross=True):
    row = perp(symbol)
    if leverage > row["maxLeverage"]:
        raise Refused(f"{row['coin']} allows at most {row['maxLeverage']}x")
    return dict(
        action="leverage",
        symbol=row["coin"],
        dex=dex_of(row),
        leverage=leverage,
        cross=cross,
    )


def build_cancel(address, oid, symbol=None):
    dex, order = open_order(address, oid, symbol)
    return dict(
        action="cancel",
        symbol=order["coin"],
        dex=dex,
        oid=str(oid),
        quantity=order["sz"],
        price=order["limitPx"],
        side=order["side"],
    )


def validate(row):
    address = row["address"]
    cfg = credentials(row["owner"], address)
    if not cfg:
        raise Refused("Testnet signing is disabled")
    signer = Account.from_key(cfg["agentKey"])
    role = info("userRole", user=signer.address)
    if role.get("role") != "agent" or role["data"]["user"].lower() != address.lower():
        raise Refused("Testnet agent authorization missing or revoked")
    draft = row["draft"]
    dex = draft.get("dex", "")
    action = draft["action"]
    if action == "cancel":
        if build_cancel(address, draft["oid"], draft["symbol"]) != draft:
            raise Refused("Order changed. Review again")
    elif action == "cancel_all":
        live = {str(x["oid"]) for x in info("openOrders", user=address, **scope(dex))}
        if not any(o["oid"] in live for o in draft["orders"]):
            raise Refused("Those orders are no longer open")
    elif action == "modify":
        open_order(address, draft["oid"], draft["symbol"])
    elif action == "order":
        state = info("clearinghouseState", user=address, **scope(dex))
        pos = next(
            (
                v["position"]
                for v in state["assetPositions"]
                if v["position"]["coin"] == draft["symbol"]
            ),
            None,
        )
        size = D(pos["szi"]) if pos else D(0)
        if draft["reduceOnly"]:
            # Exits lower risk, so the per-order cap applies only to new exposure.
            held = size if draft["side"] == "sell" else -size
            if held < D(draft["quantity"]):
                raise Refused("Insufficient position to reduce")
        elif D(draft["notional"]) > D(str(cfg.get("maxOrderUsd", 100))):
            raise Refused("Above Testnet order cap")
        elif D(state["withdrawable"]) < D(draft["notional"]):
            raise Refused(
                "Insufficient available balance"
                + (
                    f" on the {dex} dex. Hyperliquid keeps separate margin per "
                    "builder-deployed dex; transfer USDC there first"
                    if dex
                    else ""
                )
            )
        mid = midpoint(draft["symbol"])
        if not draft.get("trigger") and abs(mid / D(draft["mid"]) - 1) > D("0.01"):
            raise Refused("Quote changed. Review again")
    return signer


def submit(row):
    signer = validate(row)
    d = row["draft"]
    client = Exchange(
        signer,
        TESTNET_API_URL,
        account_address=row["address"],
        perp_dexs=["", d["dex"]] if d.get("dex") else None,
        timeout=8,
    )
    expiry = int(row["expires"].timestamp() * 1000)
    if expiry <= int(time.time() * 1000):
        raise Refused("Approval expired")
    client.set_expires_after(expiry)
    action = d["action"]
    if action == "leverage":
        response = client.update_leverage(d["leverage"], d["symbol"], d["cross"])
        if response["status"] == "err":
            return "rejected", {"reason": str(response["response"])[:220]}
        return "applied", {"leverage": d["leverage"], "cross": d["cross"]}
    if action == "cancel_all":
        response = client.bulk_cancel(
            [{"coin": o["coin"], "oid": int(o["oid"])} for o in d["orders"]]
        )
        if response["status"] == "err":
            return "rejected", {"reason": str(response["response"])[:220]}
        statuses = response["response"]["data"]["statuses"]
        done = sum(1 for x in statuses if x == "success")
        errors = [x["error"][:120] for x in statuses if isinstance(x, dict)]
        if not done:
            return "rejected", {"reason": "; ".join(errors)[:220] or "Not cancelled"}
        return "cancelled", {"count": done, "errors": errors[:5]}
    if action == "cancel":
        response = client.cancel(d["symbol"], int(d["oid"]))
    elif action == "modify":
        response = client.modify_order(
            int(d["oid"]),
            d["symbol"],
            d["side"] == "buy",
            float(d["quantity"]),
            float(d["price"]),
            {"limit": {"tif": "Gtc"}},
            reduce_only=d["reduceOnly"],
        )
    else:
        kind = (
            {
                "trigger": {
                    "triggerPx": float(d["trigger"]),
                    "isMarket": True,
                    "tpsl": d["tpsl"],
                }
            }
            if d.get("trigger")
            else {"limit": {"tif": d["tif"]}}
        )
        response = client.order(
            d["symbol"],
            d["side"] == "buy",
            float(d["quantity"]),
            float(d["price"]),
            kind,
            reduce_only=d["reduceOnly"],
            cloid=Cloid("0x" + row["id"].hex),
        )
    if response["status"] == "err":
        return "rejected", {"reason": str(response["response"])[:220]}
    data = response["response"].get("data")
    if not data:  # A modify can answer with a bare acknowledgement.
        return "resting", {"oid": d.get("oid")}
    result = data["statuses"][0]
    if result == "success":
        return "cancelled", {"oid": d["oid"]}
    if "error" in result:
        return "rejected", {"reason": result["error"][:220]}
    for flag in ("resting", "filled"):
        if flag in result:
            return flag, result[flag]
    return "unknown", {}


def reconcile(row):
    d = row["draft"]
    action = d["action"]
    if action == "leverage":
        data = info("activeAssetData", user=row["address"], coin=d["symbol"])
        lev = data.get("leverage") or {}
        if (
            lev.get("value") == d["leverage"]
            and (lev.get("type") == "cross") == d["cross"]
        ):
            return "applied", {"leverage": d["leverage"], "cross": d["cross"]}
        return "unknown", row["receipt"]
    if action == "cancel_all":
        live = {
            str(x["oid"])
            for x in info("openOrders", user=row["address"], **scope(d.get("dex", "")))
        }
        if not any(o["oid"] in live for o in d["orders"]):
            return "cancelled", {"count": len(d["orders"])}
        return "unknown", row["receipt"]
    if action == "cancel":
        oid = int(d["oid"])
    elif action == "modify":
        oid = int(row["receipt"].get("oid") or d["oid"])
    else:
        oid = "0x" + UUID(str(row["id"])).hex
    result = info("orderStatus", user=row["address"], oid=oid)
    if result.get("status") != "order":
        return "unknown", row["receipt"]
    record = result["order"]
    order = record["order"]
    fills = info("userFills", user=row["address"])
    previous = row["receipt"].get("fills", [])
    matched = {x["tid"]: x for x in previous + fills if x["oid"] == order["oid"]}
    quantity = sum((D(x["sz"]) for x in matched.values()), D(0))
    total = sum((D(x["sz"]) * D(x["px"]) for x in matched.values()), D(0))
    if quantity < D(row["receipt"].get("totalSz", "0")):
        # A bounded userFills window must never erase previously verified fills.
        return row["state"], row["receipt"]
    # One spelling for both the submit receipt and the exchange status.
    state = "cancelled" if record["status"] == "canceled" else record["status"]
    if state == "filled" and not quantity:
        # Exchange status can change before the fills feed catches up.
        return "unknown", row["receipt"]
    if state == "open" and quantity:
        state = "partial"
    return state, dict(
        oid=order["oid"],
        totalSz=str(quantity),
        avgPx=str(total / quantity) if quantity else None,
        remaining=order["sz"],
        fills=list(matched.values()),
    )
