"""Enabling a research feed after a plan is saved cannot change its input bars."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest

from app import database, worker
from app.automation import work
from app.market import hyperliquid
from tests.support.models import plan
from tests.support.workspace import P, post, wait_for_job


@pytest.mark.parametrize("premium", ["0", "1"], ids=["standard", "premium"])
@pytest.mark.parametrize(
    "source,label,close",
    [("yahoo", "Yahoo Finance", 111), ("hyperliquid", "Hyperliquid Testnet", 222)],
)
def test_frozen_history_ignores_new_price_provider(
    clients, premium, monkeypatch, source, label, close
):
    a, b = clients
    owner = UUID(post(a, "identity")["id"])
    spec = plan(symbol="ETH", source=source).model_dump()
    key = work.add(owner, "experiment", spec, "qa-history")["id"]
    path = P + "runs/" + str(key)
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "offline-fixture-only")
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", premium)
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    # The current day is not complete and must be absent even if it carries a price.
    stamps = [
        int((midnight - timedelta(days=i)).timestamp()) for i in range(160, -1, -1)
    ]
    calls = []

    def get(url, **kwargs):
        calls.append(str(url))
        assert str(url).endswith("/chart/ETH-USD")
        values = [111] * 160 + [999]
        result = dict(
            meta=dict(
                symbol="ETH-USD", currency="USD", instrumentType="CRYPTOCURRENCY"
            ),
            timestamp=stamps,
            indicators=dict(
                quote=[dict.fromkeys(("open", "high", "low", "close"), values)]
            ),
        )
        return httpx.Response(
            200, json={"chart": {"result": [result]}}, request=httpx.Request("GET", url)
        )

    def info(kind, req):
        calls.append(kind)
        assert (
            kind == "candleSnapshot"
            and req["coin"] == "ETH"
            and req["interval"] == "1d"
        )
        return [
            dict(t=t * 1000, **dict.fromkeys("ohlc", 222 if t < stamps[-1] else 999))
            for t in stamps
        ]

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(hyperliquid, "info", info)
    assert a.post(path).json()["status"] == "Running"
    wait_for_job(worker.once)
    report = a.get(path).json()
    assert report["status"] == "Completed" and report["data"]["source"] == label
    with database.connect() as db:
        frozen = work.item(db, owner, key)
    assert frozen["spec"]["source"] == source
    rows = frozen["result"]["bars"]
    assert len(rows) == 160 and all(row[-1] == str(close) for row in rows)
    assert rows[-1][0] == (midnight.date() - timedelta(days=1)).isoformat()
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    assert a.get(path).json() == report and b.get(path).status_code == 404
    assert len(calls) == 1
