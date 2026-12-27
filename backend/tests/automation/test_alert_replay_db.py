"""Only fixtures can supply data. A replay never approves or submits anything."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app import database
from app.automation import work
from app.errors import Unavailable
from app.market import markets

API = "/api/v1/"
STEP = 4 * 3600 * 1000


def hourly_bars(name, req):
    assert name == "candleSnapshot" and req["coin"] == "ETH"
    assert req["interval"] == "4h" and req["startTime"] % (6 * STEP) == 0
    assert req["endTime"] - req["startTime"] + 1 == 180 * STEP
    return [
        dict(t=req["startTime"] + i * STEP, o="100", h="102", l="99", c="101")
        for i in range(180)
    ]


def prepare(client, **overrides):
    spec = (
        dict(
            kind="alert", symbol="ETH", basis="utc_open", threshold=3, direction="below"
        )
        | overrides
    )
    res = client.post(API + "prepare", json=spec)
    assert res.is_success, res.text
    return {"id": res.json()["id"]}


def test_utc_replay_read_only_draft_cross_user_and_daily_reset(clients, monkeypatch):
    a, b = clients
    item = prepare(a, side="buy", usd=97)
    owner = UUID(a.post(API + "identity").json()["id"])
    with database.connect() as db:
        before = work.item(db, owner, item["id"])

    def candles(name, req):
        rows = hourly_bars(name, req)
        # Intraday touch followed by rebound. Count only once despite two hits.
        rows[1]["l"] = "97"
        rows[2]["l"] = "94"
        # The next UTC day uses its own open, not yesterday's.
        rows[6].update(o="90", l="89")
        rows[7]["l"] = "96"
        rows[-1].update(l="93", c="95")
        # Current day and pre-window candles must not contribute.
        rows.append(rows[1] | dict(t=req["endTime"] + 1))
        rows.append(rows[1] | dict(t=req["startTime"] - STEP))
        return list(reversed(rows))

    monkeypatch.setattr(markets, "call", lambda *a, **k: pytest.fail("no access"))
    assert b.post(API + "alert-replay", json=item).status_code == 404
    assert (
        a.post(API + "alert-replay", json=prepare(a, basis="price")).status_code == 422
    )
    assert a.post(API + "alert-replay", json=item | dict(usd=50)).status_code == 422
    monkeypatch.setattr(markets, "call", candles)
    res = a.post(API + "alert-replay", json=item)
    assert res.is_success, res.text
    result = res.json()
    today = datetime.now(UTC).date()
    assert result["start"] == str(today - timedelta(days=30))
    assert result["end"] == str(today - timedelta(days=1))
    assert result["validDays"] == 30 and result["missingDays"] == 0
    assert result["hits"] == 2 and result["net"] == "2.00"
    assert result["entries"] == [
        dict(date=result["start"], price="97", close="101", net="4.00"),
        dict(date=result["end"], price="97", close="95", net="-2.00"),
    ]
    with database.connect() as db:
        assert work.item(db, owner, item["id"]) == before
    assert not a.get(API + "operations").json()["trades"]


def test_utc_replay_reports_incomplete_days_and_missing_amount(clients, monkeypatch):
    a, _ = clients
    alert = prepare(a, direction="above")
    short = prepare(a, direction="above", side="sell", usd=103, reduce=False)
    # Without reduce=false a sell only reduces a long, which needs a real position.
    exit_only = prepare(a, direction="above", side="sell", usd=103)

    def partial(name, req):
        rows = hourly_bars(name, req)
        rows[0].update(h="104")
        rows[6].update(h="105")
        rows[13].update(l="NaN")
        rows.append(rows[21])  # duplicate
        del rows[8]  # gap on a day with an apparent hit
        return rows

    monkeypatch.setattr(markets, "call", partial)
    for item, net in ((alert, None), (short, "2.00"), (exit_only, None)):
        result = a.post(API + "alert-replay", json=item).json()
        assert result["validDays"] == 27 and result["missingDays"] == 3
        assert result["hits"] == 1 and result["net"] is None
        assert result["entries"][0]["net"] == net
    monkeypatch.setattr(markets, "call", lambda *a, **kw: [])
    empty = a.post(API + "alert-replay", json=short).json()
    assert empty["validDays"] == 0 and empty["missingDays"] == 30
    assert empty["net"] is None and empty["entries"] == []

    def offline(*a, **kw):
        raise Unavailable("offline")

    monkeypatch.setattr(markets, "call", offline)
    assert a.post(API + "alert-replay", json=alert).status_code == 503


def test_utc_replay_fills_at_a_4h_open_that_gapped_past_the_threshold(
    clients, monkeypatch
):
    a, _ = clients
    dip = prepare(a, side="buy", usd=95)
    spike = prepare(a, direction="above", side="sell", usd=105, reduce=False)

    def gapped(name, req):
        rows = hourly_bars(name, req)
        # Day 2 opens at 100; its third bar opens at 95, below the 97 threshold.
        rows[14].update(o="95", l="94")
        # Day 4 opens at 100; its second bar opens at 105, above the 103 threshold.
        rows[25].update(o="105", h="106", l="101")
        return rows

    monkeypatch.setattr(markets, "call", gapped)
    (entry,) = a.post(API + "alert-replay", json=dip).json()["entries"]
    assert entry["price"] == "95" and entry["net"] == "6.00"
    (entry,) = a.post(API + "alert-replay", json=spike).json()["entries"]
    assert entry["price"] == "105" and entry["net"] == "4.00"
