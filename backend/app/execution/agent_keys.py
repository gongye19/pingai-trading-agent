"""Only the execution service can unwrap a Testnet agent signing key."""

import base64
import json
import os
import secrets

from Crypto.Cipher import AES
from dotenv import dotenv_values
from eth_account import Account

from app import public_access
from app.database import ROOT, connect


def hosted():
    return (
        "PINGAI_PUBLIC_ORIGIN" in os.environ
        or "PINGAI_SERVICE_TOKEN" in os.environ
        or "SERVICE_TOKEN" in os.environ
        or any(name.startswith("RAILWAY_") for name in os.environ)
    )


def key():
    value = os.getenv("PINGAI_AGENT_KEY")
    if value is None and not hosted():
        value = dotenv_values(ROOT / ".env", interpolate=False).get("PINGAI_AGENT_KEY")
    try:
        raw = base64.b64decode(value or "", validate=True)
    except ValueError:
        return None
    return raw if len(raw) == 32 else None


def manual(owner, address):
    if hosted() or not address:
        return None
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


def cipher(master, row, iv):
    box = AES.new(master, AES.MODE_GCM, nonce=iv)
    # Bind the ciphertext to the exact challenge and workspace on this network.
    context = [str(row[k]) for k in ("owner", "id", "address", "agent", "nonce")]
    box.update(json.dumps(["Hyperliquid Testnet", *context]).encode())
    return box


def seal(master, row, private):
    iv = secrets.token_bytes(12)
    data, tag = cipher(master, row, iv).encrypt_and_digest(bytes(private))
    return iv + tag + data


def unseal(master, row):
    data = row["sealed"]
    if not master or not data or len(data) != 60:
        return None
    try:
        raw = cipher(master, row, data[:12]).decrypt_and_verify(data[28:], data[12:28])
        if Account.from_key(raw).address.lower() == row["agent"]:
            return raw
    except ValueError:
        return None
    return None


def credentials(owner, address):
    """Never infer a signer from the public address, or reuse another owner's key."""
    if public_access.research_only():
        return None
    local = manual(owner, address)
    master = key()
    if not master:
        return local
    with connect() as db:
        row = db.execute(
            """SELECT a.* FROM testnet_agents a JOIN testnet_accounts b
               USING (owner,address) WHERE owner=%s AND address=%s
               AND a.state='active' AND valid_until > now()""",
            (owner, address.lower()),
        ).fetchone()
    if not row:
        return local
    if local:  # Two enabled signer sources are ambiguous. Do not choose silently.
        return None
    raw = unseal(master, row)
    return {"agentKey": raw, "managed": row["id"]} if raw else None
