"""One specific Hyperliquid Testnet user-signed action. No signing endpoint."""

import re
from datetime import UTC, datetime

import httpx
from eth_account import Account
from eth_account.messages import encode_typed_data
from hyperliquid.utils.constants import TESTNET_API_URL
from hyperliquid.utils.signing import user_signed_payload

from app.errors import Invalid, Unavailable
from app.market import hyperliquid

CHAIN = "0x66eee"  # Arbitrum Sepolia, as in the official Python SDK's sign_agent.
PRIMARY = "HyperliquidTransaction:ApproveAgent"
FIELDS = [
    {"name": "hyperliquidChain", "type": "string"},
    {"name": "agentAddress", "type": "address"},
    {"name": "agentName", "type": "string"},
    {"name": "nonce", "type": "uint64"},
]


def name(challenge):
    # Reusing a name would replace the existing agent on Hyperliquid.
    return "PingAI-" + challenge.hex[:8]


def action(row):
    return dict(
        type="approveAgent",
        signatureChainId=CHAIN,
        hyperliquidChain="Testnet",
        agentAddress=row["agent"],
        agentName=name(row["id"]),
        nonce=row["nonce"],
    )


def typed_data(row):
    body = action(row)
    data = user_signed_payload(PRIMARY, FIELDS, body)
    # Browser wallets expect only the four typed fields in the signed message.
    data["message"] = {f["name"]: body[f["name"]] for f in FIELDS}
    return data


def verify(row, signature):
    """Recover only against server-owned fields. The browser cannot set the action."""
    if not re.fullmatch(r"0x[0-9a-fA-F]{130}", signature):
        raise Invalid("Expected a 65-byte Ethereum signature")
    raw = bytes.fromhex(signature[2:])
    v = raw[-1]
    if v in (0, 1):
        v += 27
    if v not in (27, 28):
        raise Invalid("Invalid signature recovery id")
    r, s = int.from_bytes(raw[:32]), int.from_bytes(raw[32:64])
    message = encode_typed_data(full_message=typed_data(row))
    try:
        signer = Account.recover_message(message, vrs=(v, r, s))
    except Exception:
        raise Invalid("Invalid approval signature") from None
    if signer.lower() != row["address"]:
        raise Invalid("Sign with the connected Testnet account")
    return {"r": hex(r), "s": hex(s), "v": v}


def send(row, signature):
    """Only a definite venue rejection is final. A timeout never triggers a retry."""
    try:
        result = httpx.post(
            TESTNET_API_URL + "/exchange",
            json=dict(action=action(row), signature=signature, nonce=row["nonce"]),
            timeout=8,
            follow_redirects=False,
        )
        result.raise_for_status()
        status = result.json().get("status")
    except (httpx.HTTPError, TimeoutError, ValueError, AttributeError):
        return "unknown"
    return status if status in ("ok", "err") else "unknown"


def authorization(address, agent, agent_name):
    """Both the role and the named, unexpired authorization must match."""
    try:
        role = hyperliquid.info("userRole", user=agent)
        if role["role"] != "agent" or role["data"]["user"].lower() != address:
            return None
        grants = hyperliquid.info("extraAgents", user=address)
        for grant in grants:
            if grant["address"].lower() == agent and grant["name"] == agent_name:
                end = datetime.fromtimestamp(grant["validUntil"] / 1000, UTC)
                return end if end > datetime.now(UTC) else None
        return None
    except (
        httpx.HTTPError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
    ):
        raise Unavailable("Could not verify Testnet authorization") from None
