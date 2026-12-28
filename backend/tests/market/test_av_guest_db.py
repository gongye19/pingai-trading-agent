"""An anonymous research turn cannot use locally configured paid feeds."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.automation import alpha_vantage, signals, sources
from app.main import app
from app.market import market_data
from tests.api.test_public import HEADERS, configure
from tests.support.http import stream
from tests.support.models import call, returns
from tests.support.workspace import model, post


@pytest.mark.parametrize("railway", [False, True], ids=["public", "railway"])
def test_guest_prefetch_and_news_use_public_sources(clients, monkeypatch, railway):
    configure(monkeypatch)
    if railway:
        monkeypatch.setenv("RAILWAY_AV_TEST", "")
    key = "offline-only-sentinel"
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", key)
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", "1")
    unexpected = []

    def forbidden(*args, **kwargs):
        unexpected.append("private or network access")
        pytest.fail("Guest consulted local settings or an unstubbed provider")

    monkeypatch.setattr(alpha_vantage, "local_env", forbidden)
    monkeypatch.setattr(httpx, "get", forbidden)
    monkeypatch.setattr(sources, "treg", forbidden)
    monkeypatch.setattr(
        market_data,
        "search",
        lambda q: dict(source="Yahoo Finance search", query=q, matches=[]),
    )

    def headlines(query, source):
        assert source in {"Yahoo Finance", "Hacker News"}
        return [
            dict(
                title=f"{query} public fixture",
                date=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
                url="https://example.invalid/public",
            )
        ]

    monkeypatch.setattr(signals, "headlines", headlines)
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as guest:
        post(guest, "identity")
        seen = model(monkeypatch, "No conclusion.")
        reply = post(guest, "chat", session_id="guest", question="我觉得Nvidia被高估了")
        evidence = json.loads(seen[0][0].parts[0].content)["context"]["research"]
        assert "public fixture" in str(evidence)
        assert "Yahoo Finance" in str(reply["sources"])

        seen = model(monkeypatch, call("news", query="NVDA"), "Read the headlines.")
        events = stream(guest, "chat", session_id="news", question="NVDA news?")
        assert events[-1]["type"] == "done"
        result = returns(seen)[0]
        assert result["results"][0]["title"] == "NVDA public fixture"
        assert result["source"].startswith("Yahoo Finance")
        assert result["source"] in events[-1]["reply"]["sources"]
    assert not unexpected
    data = str((evidence, reply, events, result))
    assert key not in data and "Alpha Vantage" not in data
