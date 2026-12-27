"""Read-only Hyperliquid Testnet info transport."""

import httpx
from hyperliquid.utils.constants import TESTNET_API_URL

from app import public_access


def info(kind, **params):
    if "user" in params or "vaultAddress" in params:
        public_access.require_accounts()
    response = httpx.post(
        TESTNET_API_URL + "/info",
        json={"type": kind, **params},
        timeout=7,
        follow_redirects=False,
    )
    response.raise_for_status()
    return response.json()
