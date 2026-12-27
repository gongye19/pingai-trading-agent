import pytest
from pydantic import ValidationError

from app.automation import signals
from app.contracts import Action
from app.conversation import tools
from app.errors import VenueUnsupported
from app.market import hyperliquid


def test_open_percentage_separate_from_dollars(monkeypatch):
    spec = Action(
        kind="alert", symbol="ETH", threshold=3, basis="utc_open", direction="below"
    )

    def info(name, req):
        assert name == "candleSnapshot" and req["interval"] == "1d"
        return [{"t": req["startTime"], "o": "100"}]

    monkeypatch.setattr(hyperliquid, "info", info)
    monkeypatch.setattr(signals, "quote", lambda symbol: ("97", "fixture"))
    job = dict(kind="alert", spec=spec.model_dump(), result={})
    result, title, _ = signals.evaluate(job)
    assert title and result["change"] == "-3"
    assert not signals.evaluate(job | dict(result=result))[1]
    assert signals.evaluate(job | dict(result=result | dict(day="2000-01-01")))[1]
    # A UTC-open alert needs Hyperliquid candles, so a Yahoo ticker is a venue limit.
    stock = Action.model_validate(spec.model_dump() | dict(symbol="AAPL"))
    with pytest.raises(VenueUnsupported):
        tools.dispatch("owner", stock)
    with pytest.raises(ValidationError):
        Action.model_validate(spec.model_dump() | dict(threshold=100))


def test_x_uses_only_configured_access(monkeypatch):
    monkeypatch.setattr(
        signals, "x_token", lambda uid: "test" if uid == "owner" else None
    )

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [dict(id="3", text="one", created_at="today")]}

    def fake(url, headers, params, timeout):
        assert url == "https://api.x.com/2/tweets/search/recent"
        assert params["query"] == "AI" and headers["Authorization"] == "Bearer test"
        return Response()

    monkeypatch.setattr(signals.httpx, "get", fake)
    with pytest.raises(ValueError):
        signals.headlines("AI", "X", "other")
    assert signals.headlines("AI", "X", "owner")[0]["url"] == "https://x.com/i/status/3"


def test_research_urls_and_duplicates(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "news": [
                    dict(title="x", link=u, providerPublishTime=1)
                    for u in (
                        "https://example.org",
                        "javascript:alert(1)",
                        "https://example.org",
                    )
                ]
            }

    monkeypatch.setattr(signals.httpx, "get", lambda *a, **k: Response())
    assert len(signals.headlines("AI", "Yahoo Finance")) == 1
