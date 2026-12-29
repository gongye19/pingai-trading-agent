"""Opt-in, real Postgres tests in a per-run schema. No provider requests."""

import os
from uuid import uuid4

import psycopg
import pytest
from eth_account import Account
from fastapi.testclient import TestClient
from hyperliquid.api import API
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import database
from app.automation import alpha_vantage
from app.conversation import intent, interpreter
from app.execution import testnet
from app.main import app
from app.market import hyperliquid, markets

prefix = "/api/v1/"
PERPS = ("BTC", "ETH", "SOL", "HYPE", "AVAX")


@pytest.fixture(autouse=True)
def offline_markets(request, monkeypatch):
    """No test fetches the live Hyperliquid directory; test_markets fakes the API."""
    if request.module.__name__.endswith("test_markets"):
        return
    rows = [
        dict(
            coin=c,
            base=c,
            kind="perp",
            dex="main",
            collateral="USDC",
            maxLeverage=10,
            szDecimals=4,
            isolatedOnly=False,
            delisted=False,
        )
        for c in PERPS
    ]
    monkeypatch.setattr(markets, "directory", lambda: rows)


@pytest.fixture(autouse=True)
def no_alpha_vantage_key(monkeypatch):
    """No test reads a real Alpha Vantage setting from the environment or .env."""
    for name in [n for n in os.environ if n.startswith("ALPHA_VANTAGE_")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(alpha_vantage, "local_env", lambda: {})


@pytest.fixture(autouse=True)
def intent_allows(monkeypatch):
    """The intent check is a model call; tests stand in a yes unless they say no."""

    async def allow(question, earlier, proposal):
        return True

    monkeypatch.setattr(intent, "judge", allow)


@pytest.fixture(autouse=True)
def unread_tasks(monkeypatch):
    """The task reading is a model call. Without a scripted reading a message reads
    as about no task, so nothing starts from a draft (tests.support.readings). A
    test of a failed reading scripts None."""

    async def ordinary(latest, earlier, before, draft):
        return interpreter.Reading(act="other", market="unstated")

    monkeypatch.setattr(interpreter, "read", ordinary)


@pytest.fixture(autouse=True)
def memory_drafts(request, monkeypatch):
    """Tests without the database keep task drafts in memory with the same rules."""
    if "clients" not in request.fixturenames:
        from tests.support.drafts import install

        install(monkeypatch)


headers = {"x-pingai": "workspace"}


@pytest.fixture
def clients(monkeypatch):
    if not os.getenv("PINGAI_TEST_DB"):
        pytest.skip("Run make db-test against local Postgres")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    original = database.url()
    assert original
    params = conninfo_to_dict(original)
    assert params.get("host") == "127.0.0.1" and not params.get("hostaddr")
    assert params.get("port") in {"55437", "55438"} and params.get("dbname") == "pingai"
    schema = "test_" + uuid4().hex
    with psycopg.connect(original, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv(
                "DATABASE_URL",
                make_conninfo(original, options=f"-csearch_path={schema},public"),
            )
            database.migrate()
            database.migrate()
            with (
                TestClient(app, headers=headers) as a,
                TestClient(app, headers=headers) as b,
            ):
                assert (
                    a.post(prefix + "identity").json()["id"]
                    != b.post(prefix + "identity").json()["id"]
                )
                yield a, b
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


@pytest.fixture
def exchange(monkeypatch):
    address = "0x" + "1" * 40
    info = {
        "meta": {"universe": [{"name": "ETH", "szDecimals": 4}]},
        "allMids": {"ETH": "2000"},
        "spotMeta": {"tokens": [], "universe": []},
        "userRole": {"role": "agent", "data": {"user": address}},
        "clearinghouseState": {
            "withdrawable": "500",
            "assetPositions": [],
            "marginSummary": {"accountValue": "500", "totalMarginUsed": "0"},
        },
        "historicalOrders": [],
        "userFills": [],
        "openOrders": [dict(coin="ETH", oid=123, sz="0.01", limitPx="1900", side="B")],
    }
    submitted = []

    def read(name, dex=None):
        # Builder-dex reads fall back to the main-dex fixture unless set per dex.
        return info.get((name, dex), info[name])

    def fake(self, url_path, payload=None):
        assert self.base_url == "https://api.hyperliquid-testnet.xyz"
        if url_path == "/info":
            return read(payload["type"], payload.get("dex") or None)
        assert (
            url_path == "/exchange" and payload["signature"] and payload["expiresAfter"]
        )
        submitted.append(payload["action"])
        if payload["action"]["type"] in info.get("replies", {}):
            return info["replies"][payload["action"]["type"]]
        if payload["action"]["type"] == "order":
            raise TimeoutError()
        return {"status": "ok", "response": {"data": {"statuses": ["success"]}}}

    monkeypatch.setattr(API, "post", fake)
    monkeypatch.setattr(
        hyperliquid, "info", lambda name, **kw: read(name, kw.get("dex"))
    )
    cfg = {}
    monkeypatch.setattr(testnet, "credentials", lambda *args: cfg or None)
    return address, cfg, info, submitted


@pytest.fixture
def signed_exchange(clients, exchange):
    """Bind a synthetic address and use an ephemeral SDK key only on fake transport."""
    a, _ = clients
    address, cfg, _, _ = exchange
    a.post(prefix + "wallet", json={"address": address}).raise_for_status()
    cfg["agentKey"] = Account.create().key
    return exchange
