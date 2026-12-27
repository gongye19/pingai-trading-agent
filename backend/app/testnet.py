"""Hyperliquid Testnet perps, main and builder-deployed. No mainnet or free signing.

Every order is reviewed by a person first. Spot and isolated-only markets are not built.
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
from .database import ROOT
from .errors import Invalid, NotBuilt

D = Decimal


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


def build_order(symbol, side, usd, limit=None, exit_quantity=None, reduce=None):
    if side not in {"buy", "sell"}:
        raise Refused("Side must be buy or sell")
    row = perp(symbol)
    mid = markets.mid(row)
    digits = row["szDecimals"]
    buy = side == "buy"
    # Sells reduce a long unless the reviewer asked to open a short.
    reduce_only = (not buy) if reduce is None else reduce
    px = D(str(limit)) if limit else mid * (D("1.005") if buy else D("0.995"))
    tick = D(10) ** -max(0, min(6 - digits, 4 - px.adjusted()))
    price = px.quantize(tick, rounding=ROUND_DOWN if buy else ROUND_UP)
    if not price.is_finite() or price <= 0 or (limit and price != px):
        raise Refused("Invalid limit price or tick size")
    quantity = (D(str(usd)) / price).quantize(D(10) ** -digits, rounding=ROUND_DOWN)
    if exit_quantity is not None:
        if not reduce_only or exit_quantity.quantize(D(10) ** -digits) != exit_quantity:
            raise Refused("Invalid exit quantity")
        quantity = exit_quantity
    notional = quantity * price
    if not D(10) <= notional <= D(1000):
        raise Refused("Rounded order must be between 10 and 1000 USD")
    return dict(
        action="order",
        symbol=row["coin"],
        dex="" if row["dex"] == "main" else row["dex"],
        side=side,
        quantity=str(quantity),
        price=str(price),
        mid=str(mid),
        notional=str(notional),
        tif="Gtc" if limit else "Ioc",
        reduceOnly=reduce_only,
    )


def build_cancel(address, oid, symbol=None):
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
    if draft["action"] == "cancel":
        if build_cancel(address, draft["oid"], draft["symbol"]) != draft:
            raise Refused("Order changed. Review again")
    else:
        if D(draft["notional"]) > D(str(cfg.get("maxOrderUsd", 100))):
            raise Refused("Above Testnet order cap")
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
            held = size if draft["side"] == "sell" else -size
            if held < D(draft["quantity"]):
                raise Refused("Insufficient position to reduce")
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
        if abs(mid / D(draft["mid"]) - 1) > D("0.01"):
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
    if d["action"] == "cancel":
        response = client.cancel(d["symbol"], int(d["oid"]))
    else:
        response = client.order(
            d["symbol"],
            d["side"] == "buy",
            float(d["quantity"]),
            float(d["price"]),
            {"limit": {"tif": d["tif"]}},
            reduce_only=d["reduceOnly"],
            cloid=Cloid("0x" + row["id"].hex),
        )
    if response["status"] == "err":
        return "rejected", {"reason": str(response["response"])[:220]}
    result = response["response"]["data"]["statuses"][0]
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
    oid = int(d["oid"]) if d["action"] == "cancel" else "0x" + UUID(str(row["id"])).hex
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
