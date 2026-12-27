"""Opt-in, real Postgres tests in a per-run schema. No provider requests."""

import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import database, markets
from app.main import app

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
