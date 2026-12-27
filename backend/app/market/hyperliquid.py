"""Read-only Hyperliquid Testnet info transport."""

import httpx
from hyperliquid.utils.constants import TESTNET_API_URL


def info(kind, **params):
    response = httpx.post(
        TESTNET_API_URL + "/info",
        json={"type": kind, **params},
        timeout=7,
        follow_redirects=False,
    )
    response.raise_for_status()
    return response.json()
