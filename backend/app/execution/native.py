"""Testnet market identity and native TWAP wire format. No generic signing API."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from hyperliquid.utils.signing import get_timestamp_ms, sign_l1_action

from app.errors import Invalid
from app.market import hyperliquid, markets


class Refused(Invalid):
    """An actionable check failed before submission."""


def spot(symbol: str, meta=None) -> dict:
    meta = meta if meta is not None else markets.call("spotMeta")
    pairs = [r for r in markets.spot_rows(meta) if r["coin"] == symbol]
    if len(pairs) != 1:
        raise Refused("Select one exact Testnet spot coin from find_market")
    row = pairs[0]
    index = row["index"]
    if (
        type(index) is not int
        or not 0 <= index < 90000
        or row["delisted"]
        or not row["base"]
        or type(row["baseToken"]) is not int
        or row["baseToken"] <= 0
        or row["quote"] != "USDC"
        or row["quoteToken"] != 0
        or type(row["szDecimals"]) is not int
        or not 0 <= row["szDecimals"] <= 8
        or symbol not in (f"@{index}", f"{row['base']}/USDC")
        or sum(p["index"] == index for p in meta["universe"]) != 1
    ):
        raise Refused(
            "Use a live Testnet USDC spot pair with valid token and pair indices"
        )
    return row


def identity(row: dict) -> dict:
    if row["kind"] == "spot":
        return dict(
            market="spot",
            asset=10000 + row["index"],
            base=row["base"],
            quote=row["quote"],
            baseToken=row["baseToken"],
            quoteToken=row["quoteToken"],
            szDecimals=row["szDecimals"],
        )
    dex = row["dex"]
    offset = 0
    if dex != "main":
        names = [(d or {}).get("name") for d in markets.call("perpDexs")]
        if dex not in names[1:]:
            raise Refused("Unknown Testnet perp dex")
        offset = 100000 + 10000 * names.index(dex)
    meta = markets.call("meta", **({} if not offset else {"dex": dex}))
    matches = [
        i
        for i, x in enumerate(meta["universe"])
        if x["name"] == row["coin"]
        and not x.get("isDelisted")
        and x["szDecimals"] == row["szDecimals"]
    ]
    if len(matches) != 1 or matches[0] >= 10000:
        raise Refused("Invalid Testnet perp asset")
    return dict(market="perp", asset=offset + matches[0], szDecimals=row["szDecimals"])


def check_balance(address: str, draft: dict, required_usd: D) -> None:
    state = hyperliquid.info("spotClearinghouseState", user=address)
    buy = draft["side"] == "buy"
    token = "quote" if buy else "base"
    rows = [
        x
        for x in state["balances"]
        if x.get("token") == draft[token + "Token"] and x.get("coin") == draft[token]
    ]
    if len(rows) != 1:
        raise Refused("Missing Testnet spot balance")
    total, held = D(rows[0]["total"]), D(rows[0]["hold"])
    required = required_usd if buy else D(draft["quantity"])
    if (
        not total.is_finite()
        or not held.is_finite()
        or held < 0
        or total - held < required
    ):
        raise Refused("Insufficient available Testnet spot balance")


def submit_twap(client, d: dict):
    if d["action"] == "twap":
        action = dict(
            type="twapOrder",
            twap=dict(
                a=d["asset"],
                b=d["side"] == "buy",
                s=format(D(d["quantity"]).normalize(), "f"),
                r=d["reduceOnly"],
                m=d["minutes"],
                t=d["randomize"],
            ),
        )
    else:
        action = dict(type="twapCancel", a=d["asset"], t=int(d["twapId"]))
    nonce = get_timestamp_ms()
    sig = sign_l1_action(
        client.wallet, action, None, nonce, client.expires_after, False
    )
    response = client.post(
        "/exchange",
        dict(
            action=action,
            nonce=nonce,
            signature=sig,
            vaultAddress=None,
            expiresAfter=client.expires_after,
        ),
    )
    if response.get("status") == "err":
        return "rejected", {"reason": str(response.get("response"))[:220]}
    result = response.get("response") or {}
    if response.get("status") != "ok" or result.get("type") != action["type"]:
        return "unknown", {}
    status = result.get("data", {}).get("status")
    if isinstance(status, dict) and status.get("error"):
        return "rejected", {"reason": str(status["error"])[:220]}
    if d["action"] == "twap_cancel" and status == "success":
        return "cancelled", {"twapId": d["twapId"]}
    if d["action"] == "twap" and isinstance(status, dict):
        key = status.get("running", {}).get("twapId")
        if type(key) is int and 0 < key < 2**64:
            return "twap_active", {"twapId": str(key)}
    return "unknown", {}


def reconcile_twap(row):
    """Only an accepted TWAP can be checked by id. Never repeat the submission."""
    receipt = row["receipt"]
    d = row["draft"]
    if row["state"] == "submitting":
        return "unknown", receipt
    if (
        d["action"] != "twap"
        or row["state"] not in ("twap_active", "unknown")
        or not receipt.get("twapId")
    ):
        return row["state"], receipt
    try:
        state, receipt = collect_slices(row)
    except Exception:
        # A failed read must not erase confirmed fills or defer the final check.
        state = row["state"]
    if state == "filled":
        receipt.pop("reason", None)
        return state, receipt
    accepted = row.get("accepted_at") or row["created"]
    deadline = accepted + timedelta(minutes=d["minutes"] + 10)
    if datetime.now(UTC) >= deadline or row["state"] == "unknown":
        return "unknown", receipt | {
            "reason": "TWAP completion unverified. Check by TWAP ID. Do not resubmit."
        }
    return state, receipt


def collect_slices(row):
    receipt = row["receipt"]
    d = row["draft"]
    fills = {x["tid"]: x for x in receipt.get("fills", [])}
    for item in hyperliquid.info("userTwapSliceFills", user=row["address"]):
        if str(item.get("twapId")) != receipt["twapId"]:
            continue
        f = item["fill"]
        if (
            f["coin"] != d["symbol"]
            or f["side"] != ("B" if d["side"] == "buy" else "A")
            or not all(D(f[k]).is_finite() and D(f[k]) > 0 for k in ("sz", "px"))
        ):
            return row["state"], receipt
        fill = {k: f[k] for k in ("tid", "sz", "px")}
        if fills.setdefault(f["tid"], fill) != fill:
            return row["state"], receipt
    size = sum((D(f["sz"]) for f in fills.values()), D(0))
    if not 0 < size <= D(d["quantity"]):
        return row["state"], receipt
    cost = sum(D(f["sz"]) * D(f["px"]) for f in fills.values())
    return ("filled" if size == D(d["quantity"]) else "twap_active"), receipt | dict(
        totalSz=str(size), avgPx=str(cost / size), fills=list(fills.values())
    )
