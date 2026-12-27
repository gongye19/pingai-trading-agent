"""Hyperliquid Testnet perps and USDC spot. No mainnet or free signing.

A person approves every request, or approved the tracked task or strategy that placed
it. Isolated-only markets require an explicit isolated tracking review.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from uuid import UUID

from eth_account import Account
from hyperliquid.exchange import Exchange
from hyperliquid.utils.constants import TESTNET_API_URL
from hyperliquid.utils.types import Cloid

from app.contracts import reduce_only as should_reduce
from app.errors import NotBuilt
from app.execution import agent_approval, agent_keys, native, tracking
from app.execution.native import Refused as Refused
from app.market import hyperliquid, markets

D = Decimal


# Hyperliquid's order value range, enforced on every built order.
MIN_ORDER_USD, MAX_ORDER_USD = 10, 1000


def perp(symbol):
    """The live perp for an exact coin; venue gaps and product gaps stay distinct."""
    row = markets.lookup(symbol)
    if row["kind"] != "perp":
        raise NotBuilt("Spot coin requires an explicit spot order")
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
            lambda name: hyperliquid.info(name, user=address), names
        )
    # Builder-deployed dexes keep separate margin; read those this wallet traded.
    dexes = sorted({f["coin"].split(":")[0] for f in fills if ":" in f["coin"]})[:4]
    extra = ([], [])
    for dex in dexes:
        extra[0].extend(
            v["position"]
            for v in hyperliquid.info("clearinghouseState", user=address, dex=dex)[
                "assetPositions"
            ]
        )
        extra[1].extend(hyperliquid.info("openOrders", user=address, dex=dex))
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
    return agent_keys.credentials(owner, address)


def dex_of(row):
    return "" if row["dex"] == "main" else row["dex"]


def rounded(px, digits, buy, spot=False):
    """Price precision: 5 significant figures, 6 (spot 8) less size decimals."""
    tick = D(10) ** -max(0, min((8 if spot else 6) - digits, 4 - px.adjusted()))
    return px.quantize(tick, rounding=ROUND_DOWN if buy else ROUND_UP)


def position(address, coin, dex=""):
    state = hyperliquid.info("clearinghouseState", user=address, **scope(dex))
    pos = next(
        (
            v["position"]
            for v in state["assetPositions"]
            if v["position"]["coin"] == coin
        ),
        None,
    )
    return D(pos["szi"]) if pos else D(0)


def build_order(
    symbol,
    side,
    usd,
    limit=None,
    exit_quantity=None,
    reduce=None,
    *,
    market="perp",
    post_only=False,
    minutes=None,
    randomize=False,
    tracked=None,
):
    if side not in {"buy", "sell"}:
        raise Refused("Side must be buy or sell")
    spot = market == "spot"
    if (
        (post_only and not limit)
        or (minutes and limit)
        or (spot and (reduce is not None or exit_quantity is not None))
    ):
        raise Refused("Incompatible Testnet order flags")
    if tracked is not None:
        if spot or minutes or limit or post_only or exit_quantity is not None:
            raise Refused("Only IOC perpetual orders can be tracked")
        row = tracking.market(tracked)
    else:
        row = native.spot(symbol) if spot else perp(symbol)
    mid = markets.mid(row)
    digits = row["szDecimals"]
    buy = side == "buy"
    reduce_only = not spot and should_reduce(side, reduce)
    px = D(str(limit)) if limit else mid * (D("1.005") if buy else D("0.995"))
    price = mid if minutes else rounded(px, digits, buy, spot)
    if not price.is_finite() or price <= 0 or (limit and price != px):
        raise Refused("Invalid limit price or tick size")
    if tracked is not None and tracked.get("quantity") is not None:
        if usd is not None:
            raise Refused("Specify quantity or USD, not both")
        quantity = tracking.size(tracked["quantity"], digits)
    else:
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
    market_info = native.identity(row) if spot or minutes else {"market": "perp"}
    if tracked is not None:
        market_info.update(tracking=True, szDecimals=digits, signer=tracked["signer"])
        if tracked.get("leverage") is not None:
            market_info.update(leverage=tracked["leverage"], cross=tracked["cross"])
    execution = (
        dict(minutes=minutes, randomize=randomize)
        if minutes
        else dict(
            price=str(price), tif="Alo" if post_only else "Gtc" if limit else "Ioc"
        )
    )
    return dict(
        action="twap" if minutes else "order",
        symbol=row["coin"],
        dex=dex_of(row),
        side=side,
        quantity=str(quantity),
        mid=str(mid),
        notional=str(notional),
        reduceOnly=reduce_only,
        **market_info,
        **execution,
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
            for x in hyperliquid.info("openOrders", user=address, **scope(dex))
            if str(x["oid"]) == str(oid)
        ),
        None,
    )
    if not order or (symbol and order["coin"] != symbol):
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
        originalSize=order["sz"],
        originalPrice=order["limitPx"],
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
        for x in hyperliquid.info("openOrders", user=address, **scope(dex))
        if (not row or x["coin"] == row["coin"]) and not is_spot_name(x["coin"])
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


def is_spot_name(coin):
    return coin.startswith("@") or "/" in coin


def build_twap_cancel(symbol, market, twap_id):
    row = native.spot(symbol) if market == "spot" else perp(symbol)
    return dict(
        action="twap_cancel",
        symbol=row["coin"],
        dex=dex_of(row),
        twapId=twap_id,
        **native.identity(row),
    )


def build_cancel(address, oid, symbol=None, market="perp"):
    dex, order = open_order(address, oid, symbol)
    if is_spot_name(order["coin"]) != (market == "spot"):
        raise Refused("Order market does not match")
    identity = (
        native.identity(native.spot(symbol)) if market == "spot" else {"market": "perp"}
    )
    return dict(
        action="cancel",
        symbol=order["coin"],
        dex="spot" if market == "spot" else dex,
        **identity,
        oid=str(oid),
        quantity=order["sz"],
        price=order["limitPx"],
        side=order["side"],
    )


def agent_id(cfg) -> str | None:
    """Missing IDs belong to the original local manual signing path only."""
    return str(cfg["managed"]) if cfg and cfg.get("managed") else None


def review_authority(owner, address) -> dict[str, str]:
    current = agent_id(credentials(owner, address)) if address else None
    return {"agentId": current} if current else {}


def signing_allowed(cfg, address):
    if not cfg:
        return False
    if not cfg.get("managed"):
        return True
    return bool(managed_authorized(cfg, address, Account.from_key(cfg["agentKey"])))


def managed_authorized(cfg, address, signer):
    return agent_approval.authorization(
        address.lower(), signer.address.lower(), agent_approval.name(cfg["managed"])
    )


def validate(row):
    address = row["address"]
    cfg = credentials(row["owner"], address)
    if not cfg:
        raise Refused("Testnet signing is disabled")
    draft = row["draft"].copy()
    # Keep review metadata out of venue order comparisons (including cancels).
    if draft.pop("agentId", None) != agent_id(cfg):
        raise Refused("Testnet agent changed. Review again.")
    signer = Account.from_key(cfg["agentKey"])
    if draft.get("tracking") and signer.address.lower() != draft["signer"]:
        raise Refused("Testnet signing key changed. Review again")
    if cfg.get("managed"):
        valid = managed_authorized(cfg, address, signer)
    else:
        role = hyperliquid.info("userRole", user=signer.address)
        valid = role.get("role") == "agent" and (
            role["data"]["user"].lower() == address.lower()
        )
    if not valid:
        raise Refused("Testnet agent authorization missing or revoked")
    dex = draft.get("dex", "")
    action = draft["action"]
    if action == "cancel":
        live = build_cancel(
            address, draft["oid"], draft["symbol"], draft.get("market", "perp")
        )
        if "market" not in draft:
            live.pop("market")
        if live != draft:
            raise Refused("Order changed. Review again")
    elif action == "cancel_all":
        live = {
            str(x["oid"])
            for x in hyperliquid.info("openOrders", user=address, **scope(dex))
        }
        if not any(o["oid"] in live for o in draft["orders"]):
            raise Refused("Those orders are no longer open")
    elif action == "modify":
        _, live = open_order(address, draft["oid"], draft["symbol"])
        if (
            live["coin"] != draft["symbol"]
            or live["side"] != ("B" if draft["side"] == "buy" else "A")
            or bool(live.get("reduceOnly")) != draft["reduceOnly"]
            or live["sz"] != draft.get("originalSize")
            or live["limitPx"] != draft.get("originalPrice")
        ):
            raise Refused("Order changed. Review again")
    if (
        action == "twap_cancel"
        and build_twap_cancel(draft["symbol"], draft["market"], draft["twapId"])
        != draft
    ):
        raise Refused("TWAP market changed. Review again")
    if action in ("order", "modify", "twap"):
        spot = draft.get("market") == "spot"
        mid = (
            markets.mid(tracking.market(draft))
            if draft.get("tracking")
            else markets.mid(native.spot(draft["symbol"]))
            if spot
            else midpoint(draft["symbol"])
        )
        if not draft.get("trigger") and abs(mid / D(draft["mid"]) - 1) > D("0.01"):
            raise Refused("Quote changed. Review again")
        risk = D(draft["notional"])
        if action == "twap":
            risk = max(risk, mid * D(draft["quantity"]))
            if risk > MAX_ORDER_USD:
                raise Refused("Above Testnet TWAP cap")
        if draft.get("tracking"):
            risk = max(risk, mid * D(draft["quantity"]))
            if risk > MAX_ORDER_USD:
                raise Refused("Above Testnet order limit")
        if not draft["reduceOnly"] and risk > tracking.cap(cfg):
            raise Refused("Above Testnet order cap")
        if spot:
            native.check_balance(address, draft, risk)
            return signer
        state = hyperliquid.info("clearinghouseState", user=address, **scope(dex))
        pos = next(
            (
                v["position"]
                for v in state["assetPositions"]
                if v["position"]["coin"] == draft["symbol"]
            ),
            None,
        )
        size = D(pos["szi"]) if pos else D(0)
        if draft.get("tracking"):
            tracking.check_exposure(address, draft, size, scope(dex))
        if draft["reduceOnly"]:
            # Exits lower risk, so the per-order cap applies only to new exposure.
            held = size if draft["side"] == "sell" else -size
            if held < D(draft["quantity"]):
                raise Refused("Insufficient position to reduce")
        elif (
            not D(state["withdrawable"]).is_finite() or D(state["withdrawable"]) < risk
        ):
            raise Refused(
                "Insufficient available balance"
                + (
                    f" on the {dex} dex. Hyperliquid keeps separate margin per "
                    "builder-deployed dex; transfer USDC there first"
                    if dex
                    else ""
                )
            )
    return signer


def _checked_client(row):
    signer = validate(row)
    d = row["draft"]
    spot = d.get("market") == "spot"
    meta = markets.call("spotMeta") if spot else {"universe": [], "tokens": []}
    if spot:
        current = native.identity(native.spot(d["symbol"], meta))
        if any(d.get(k) != v for k, v in current.items()):
            raise Refused("Spot market changed. Review again")
    client = Exchange(
        signer,
        TESTNET_API_URL,
        account_address=row["address"],
        spot_meta=meta,
        perp_dexs=["", d["dex"]] if d.get("dex") and not spot else None,
        timeout=8,
    )
    if "asset" in d or d.get("tracking"):
        asset = client.info.name_to_asset(d["symbol"])
        if ("asset" in d and asset != d["asset"]) or client.info.asset_to_sz_decimals[
            asset
        ] != d["szDecimals"]:
            raise Refused("Testnet market changed. Review again")
    expiry = int(row["expires"].timestamp() * 1000)
    if expiry <= int(time.time() * 1000):
        raise Refused("Approval expired")
    # The binding or signer can change while fetching venue metadata and risk data.
    current = credentials(row["owner"], row["address"])
    if (
        not current
        or agent_id(current) != d.get("agentId")
        or Account.from_key(current["agentKey"]).address != signer.address
    ):
        raise Refused("Testnet signing changed during preflight")
    client.set_expires_after(expiry)
    return client


def configure_tracking(row, guard):
    """One authorized leverage write at most. A missing ack never permits an order."""
    d = row["draft"]
    try:
        client = _checked_client(row)
        if tracking.matches(row["address"], d):
            return "unchanged"
    except Refused:
        raise
    except Exception:
        raise Refused("Cannot verify leverage. Request not sent.") from None
    with guard:
        try:
            reply = client.update_leverage(d["leverage"], d["symbol"], d["cross"])
            if reply["status"] == "err":
                return "rejected"
            if reply["status"] == "ok" and reply["response"]["type"] == "default":
                return "acknowledged"
        except Exception:
            pass
        return "unknown"


def submit(row, *, guard=None):
    # Before any signed operation, failure is definitive. Once a write starts,
    # transport failures must bubble up for reconciliation, never a blind retry.
    try:
        client = _checked_client(row)
        d = row["draft"]
        if (
            d.get("tracking")
            and "leverage" in d
            and not tracking.matches(row["address"], d)
        ):
            raise Refused("Testnet leverage or mode not verified. No order sent")
    except Refused:
        raise
    except Exception:
        raise Refused("Testnet preflight unavailable. Request not sent.") from None
    with guard or nullcontext():
        return _send(client, row)


def _send(client, row):
    d = row["draft"]
    action = d["action"]
    if action in ("twap", "twap_cancel"):
        return native.submit_twap(client, d)
    if action == "leverage":
        response = client.update_leverage(d["leverage"], d["symbol"], d["cross"])
        if response["status"] == "err":
            return "rejected", {"reason": str(response["response"])[:220]}
        if response["status"] != "ok":
            return "unknown", {}
        return "applied", {"leverage": d["leverage"], "cross": d["cross"]}
    if action == "cancel_all":
        response = client.bulk_cancel(
            [{"coin": o["coin"], "oid": int(o["oid"])} for o in d["orders"]]
        )
        if response["status"] == "err":
            return "rejected", {"reason": str(response["response"])[:220]}
        if response["status"] != "ok":
            return "unknown", {}
        statuses = response["response"]["data"]["statuses"]
        if len(statuses) != len(d["orders"]):
            return "unknown", {}
        done = sum(1 for x in statuses if x == "success")
        errors = [x["error"][:120] for x in statuses if isinstance(x, dict)]
        if not done:
            return "rejected", {"reason": "; ".join(errors)[:220] or "Not cancelled"}
        if done != len(d["orders"]):
            return "cancel_incomplete", {
                "count": done,
                "reason": "; ".join(errors)[:220] or "Check remaining orders",
            }
        return "cancelled", {"count": done, "errors": []}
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
            cloid=Cloid("0x" + row["id"].hex),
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
    if response["status"] != "ok":
        return "unknown", {}
    data = response["response"].get("data")
    if not data:  # A modify can answer with a bare acknowledgement.
        return "unknown", {}
    result = data["statuses"][0]
    if result == "success" and action == "cancel":
        return "cancelled", {"oid": d["oid"]}
    if "error" in result:
        return "rejected", {"reason": result["error"][:220]}
    for flag in ("resting", "filled"):
        if flag in result:
            receipt = result[flag]
            if action not in ("order", "modify") or not receipt.get("oid"):
                return "unknown", {}
            if flag == "filled":
                quantity = D(receipt["totalSz"])
                if not 0 < quantity <= D(d["quantity"]) or not D(receipt["avgPx"]) > 0:
                    return "unknown", {}
                if quantity < D(d["quantity"]):
                    return "partial", receipt
            return flag, receipt
    return "unknown", {}


def reconcile(row):
    d = row["draft"]
    action = d["action"]
    if action in ("twap", "twap_cancel"):
        return native.reconcile_twap(row)
    if action == "leverage":
        data = hyperliquid.info(
            "activeAssetData", user=row["address"], coin=d["symbol"]
        )
        lev = data.get("leverage") or {}
        if (
            lev.get("value") == d["leverage"]
            and (lev.get("type") == "cross") == d["cross"]
        ):
            return "applied", {"leverage": d["leverage"], "cross": d["cross"]}
        return "unknown", row["receipt"]
    if action == "cancel_all":
        # A disappeared order may have filled. A single history lookup bounds
        # the cost of a batch even when 50 cancellations time out at once.
        history = hyperliquid.info("historicalOrders", user=row["address"])
        statuses = {str(x["order"]["oid"]): x["status"] for x in history}
        states = [statuses.get(o["oid"]) for o in d["orders"]]
        count = states.count("canceled")
        if count == len(states):
            return "cancelled", {"count": count}
        if all(states):
            return "cancel_incomplete", {
                "count": count,
                "reason": "Check individual orders and fills",
            }
        return "unknown", row["receipt"]
    if action == "cancel":
        oid = int(d["oid"])
    elif (
        action == "modify"
        and row["receipt"].get("oid")
        and str(row["receipt"]["oid"]) != d["oid"]
    ):
        oid = int(row["receipt"]["oid"])
    else:
        # Replacements use their own client id. Never attribute the original
        # order's fills to a modification whose outcome is still unknown.
        oid = "0x" + UUID(str(row["id"])).hex
    result = hyperliquid.info("orderStatus", user=row["address"], oid=oid)
    if result.get("status") != "order":
        return "unknown", row["receipt"]
    record = result["order"]
    order = record["order"]
    known = row["receipt"].get("oid")
    if (
        (isinstance(oid, int) and oid != order["oid"])
        or (isinstance(oid, str) and order.get("cloid") and oid != order["cloid"])
        or (known and str(known) != str(order["oid"]))
        or (order.get("coin") and order["coin"] != d["symbol"])
    ):
        return "unknown", row["receipt"]
    if action == "cancel":
        if record["status"] == "canceled":
            return "cancelled", {"oid": d["oid"]}
        if record["status"] == "filled":
            return "cancel_incomplete", {
                "oid": d["oid"],
                "reason": "Order already filled",
            }
        return "unknown", row["receipt"]
    fills = hyperliquid.info("userFills", user=row["address"])
    previous = row["receipt"].get("fills", [])
    matched = {x["tid"]: x for x in previous + fills if x["oid"] == order["oid"]}
    for fill in matched.values():
        if fill.get("coin", d["symbol"]) != d["symbol"] or not all(
            D(fill[k]).is_finite() and D(fill[k]) > 0 for k in ("sz", "px")
        ):
            return "unknown", row["receipt"]
    quantity = sum((D(x["sz"]) for x in matched.values()), D(0))
    total = sum((D(x["sz"]) * D(x["px"]) for x in matched.values()), D(0))
    if quantity < D(row["receipt"].get("totalSz", "0")):
        # A bounded userFills window must never erase previously verified fills.
        return row["state"], row["receipt"]
    requested = D(d["quantity"])
    if quantity > requested or D(order.get("origSz", d["quantity"])) != requested:
        return "unknown", row["receipt"]
    # A terminal status can precede some (or all) of its individual fills.
    state = "cancelled" if record["status"] == "canceled" else record["status"]
    reason = {}
    if state.endswith("Rejected") or state == "rejected":
        if quantity:
            return "unknown", row["receipt"]
        return "rejected", {"oid": order["oid"], "reason": state}
    if state.endswith("Canceled") or state == "scheduledCancel":
        reason = {"reason": state}
        state = "cancelled"
    if state not in ("filled", "cancelled", "open", "triggered"):
        return "unknown", row["receipt"]
    if state == "triggered":
        state = "filled" if quantity == requested else "triggered"
    expected = requested if state == "filled" else requested - D(order["sz"])
    if (state == "open" and quantity) or quantity < expected:
        state = "partial" if quantity else "unknown"
    return state, dict(
        oid=order["oid"],
        totalSz=str(quantity),
        avgPx=str(total / quantity) if quantity else None,
        remaining=order["sz"],
        fills=list(matched.values()),
        **reason,
    )
