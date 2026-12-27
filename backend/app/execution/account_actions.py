"""Testnet wallet actions. No destinations, external transfers or L1 hashes."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

import httpx
from eth_account import Account
from eth_account.messages import encode_typed_data
from hyperliquid.utils import signing
from hyperliquid.utils.constants import TESTNET_API_URL
from pydantic import Field, TypeAdapter, model_validator

from app.contracts import Strict
from app.errors import Conflict, Invalid, Unavailable
from app.market import hyperliquid

Address = Annotated[str, Field(pattern=r"^0x[0-9a-fA-F]{40}$")]
CHAIN = "0x66eee"


class Transfer(Strict):
    kind: Literal["toSpot", "toPerp"]
    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,6})(\.[0-9]{1,6})?$")


class Delegate(Strict):
    kind: Literal["delegate", "undelegate"]
    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,6})(\.[0-9]{1,8})?$")
    validator: Address


class Margin(Strict):
    kind: Literal["mode"]
    mode: Literal["portfolioMargin", "unifiedAccount", "disabled"]


Intent = Annotated[Transfer | Delegate | Margin, Field(discriminator="kind")]
parse = TypeAdapter(Intent)


class Request(Strict):
    address: Address
    intent: Intent

    @model_validator(mode="after")
    def valid(self):
        if not isinstance(self.intent, Margin) and Decimal(self.intent.amount) <= 0:
            raise ValueError("Positive amount required")
        if isinstance(self.intent, Delegate) and not int(self.intent.validator, 16):
            raise ValueError("Invalid validator")
        return self


def action(address, intent, nonce):
    common = dict(signatureChainId=CHAIN, hyperliquidChain="Testnet", nonce=nonce)
    if isinstance(intent, Transfer):
        return dict(
            type="usdClassTransfer",
            amount=intent.amount,
            toPerp=intent.kind == "toPerp",
            **common,
        )
    if isinstance(intent, Delegate):
        return dict(
            type="tokenDelegate",
            validator=intent.validator.lower(),
            wei=int(Decimal(intent.amount) * 100_000_000),
            isUndelegate=intent.kind == "undelegate",
            **common,
        )
    if isinstance(intent, Margin):
        return dict(
            type="userSetAbstraction", user=address, abstraction=intent.mode, **common
        )
    raise Invalid("Unsupported account action")


def typed(body):
    name, fields = {
        "usdClassTransfer": ("UsdClassTransfer", signing.USD_CLASS_TRANSFER_SIGN_TYPES),
        "tokenDelegate": ("TokenDelegate", signing.TOKEN_DELEGATE_TYPES),
        "userSetAbstraction": (
            "UserSetAbstraction",
            signing.USER_SET_ABSTRACTION_SIGN_TYPES,
        ),
    }[body["type"]]
    payload = signing.user_signed_payload(
        "HyperliquidTransaction:" + name, fields, body
    )
    payload["message"] = {f["name"]: body[f["name"]] for f in fields}
    return payload


def verify(address, body, signature):
    raw = bytes.fromhex(signature[2:])
    r, s, v = int.from_bytes(raw[:32]), int.from_bytes(raw[32:64]), raw[64]
    if v in (0, 1):
        v += 27
    if v not in (27, 28):
        raise Invalid("Invalid signature")
    try:
        signer = Account.recover_message(
            encode_typed_data(full_message=typed(body)), vrs=(v, r, s)
        )
    except Exception:
        raise Invalid("Invalid Testnet signature") from None
    if signer.lower() != address:
        raise Invalid("Signature does not match the connected account")
    return {"r": hex(r), "s": hex(s), "v": v}


def submit(body, signature):
    try:
        response = httpx.post(
            TESTNET_API_URL + "/exchange",
            json=dict(action=body, signature=signature, nonce=body["nonce"]),
            timeout=8,
            follow_redirects=False,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("status") == "err":
            return "rejected"
        if (
            result.get("status") == "ok"
            and result.get("response", {}).get("type") == "default"
        ):
            return "accepted"
    except (httpx.HTTPError, OSError, ValueError, AttributeError):
        pass
    return "unknown"


def funds(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount.adjusted() > 20:
        raise ValueError("Invalid amount")
    return amount


def overview(address, section, vault=None):
    """Return only the requested account section. Fail independently on bad data."""

    def read(name, **kwargs):
        return hyperliquid.info(name, user=address, **kwargs)

    try:
        if section == "transfer":
            spot = read("spotClearinghouseState")["balances"]
            usdc = next((b for b in spot if b["coin"] == "USDC"), None)
            free = (
                max(Decimal(0), funds(usdc["total"]) - funds(usdc["hold"]))
                if usdc
                else Decimal(0)
            )
            return dict(
                spot=str(free),
                perp=str(funds(read("clearinghouseState")["withdrawable"])),
            )
        if section == "mode":
            current = read("userAbstraction")
            if current not in {
                "portfolioMargin",
                "disabled",
                "unifiedAccount",
                "default",
                "dexAbstraction",
            }:
                raise ValueError
            return dict(mode=current)
        if section == "staking":
            stake = read("delegatorSummary")
            positions = [
                dict(
                    validator=v["validator"].lower(),
                    amount=str(funds(v["amount"])),
                    lockedUntil=int(v["lockedUntilTimestamp"]),
                )
                for v in read("delegations")
            ]
            validators = [
                dict(
                    validator=v["validator"].lower(), name=str(v.get("name") or "")[:80]
                )
                for v in hyperliquid.info("validatorSummaries")
                if v.get("isActive")
                and not v.get("isJailed")
                and not v.get("delegationsDisabled")
            ]
            return dict(
                available=str(funds(stake["undelegated"])),
                positions=positions,
                validators=validators,
            )
        if section == "vaults":
            return dict(
                vaults=[
                    dict(
                        address=v["vaultAddress"].lower(),
                        equity=str(funds(v["equity"])),
                    )
                    for v in read("userVaultEquities")
                ]
            )
        if section == "vault" and vault:
            data = read("vaultDetails", vaultAddress=vault)
            if not data or data["vaultAddress"].lower() != vault:
                raise Invalid("Unknown Testnet vault")
            follower = next(
                (v for v in data.get("followers", []) if v["user"].lower() == address),
                {},
            )
            return dict(
                address=vault,
                name=str(data["name"])[:80],
                lockedUntil=follower.get("lockupUntil"),
                closed=data.get("isClosed"),
                allowDeposits=data.get("allowDeposits"),
            )
    except (
        httpx.HTTPError,
        OSError,
        TypeError,
        ValueError,
        AttributeError,
        KeyError,
        ArithmeticError,
    ):
        raise Unavailable("Testnet account data unavailable") from None
    raise Invalid("Unsupported account section")


def eligible(address, intent):
    if isinstance(intent, Margin):
        if overview(address, "mode")["mode"] == intent.mode:
            raise Conflict("Account already uses this mode")
        return
    amount = Decimal(intent.amount)
    if isinstance(intent, Transfer):
        key = "spot" if intent.kind == "toPerp" else "perp"
        available = Decimal(overview(address, "transfer")[key])
    else:
        stake = overview(address, "staking")
        key = intent.validator.lower()
        if intent.kind == "delegate":
            if not any(v["validator"] == key for v in stake["validators"]):
                raise Invalid("Select an active Testnet validator")
            available = Decimal(stake["available"])
        else:
            held = next((v for v in stake["positions"] if v["validator"] == key), None)
            if not held or held["lockedUntil"] > datetime.now(UTC).timestamp() * 1000:
                raise Conflict("Stake unavailable or locked")
            available = Decimal(held["amount"])
    if available < amount:
        raise Conflict("Insufficient available balance")
