import time
from threading import Barrier

import httpx
import pytest

from app.errors import Unavailable, VenueUnsupported
from app.market import hyperliquid, markets

NOW = int(time.time() * 1000)
DAY = 86_400_000


def perp(name, decimals=2, **kw):
    return dict(name=name, szDecimals=decimals, maxLeverage=10, **kw)


METAS = [
    dict(universe=[perp("BTC", 5), perp("ETH", 4), perp("kPEPE", 0)]),
    dict(
        universe=[perp("xyz:NVDA", 3), perp("xyz:XYZ100", 4)],
        collateralToken=0,
    ),
    dict(universe=[perp("thin:NVDA", marginMode="strictIsolated")]),
    dict(universe=[perp("old:NVDA", isDelisted=True)]),
]
SPOT = dict(
    tokens=[
        dict(name="USDC", index=0, szDecimals=8),
        dict(name="PURR", index=1, szDecimals=0),
    ],
    universe=[dict(name="PURR/USDC", tokens=[1, 0], index=0, isCanonical=True)],
)
CTX = {
    "main": {"BTC": "1000", "ETH": "500"},
    "xyz": {"xyz:NVDA": "1800", "xyz:XYZ100": "100"},
    "thin": {"thin:NVDA": "0"},
}


@pytest.fixture
def venue(monkeypatch):
    calls = []

    def info(kind, **params):
        calls.append((kind, params))
        if kind == "allPerpMetas":
            return METAS
        if kind == "spotMeta":
            return SPOT
        if kind == "metaAndAssetCtxs":
            dex = params.get("dex", "main")
            meta = next(
                m
                for m in METAS
                if m["universe"][0]["name"].startswith(
                    "" if dex == "main" else dex + ":"
                )
            )
            return [
                meta,
                [
                    dict(
                        markPx="100",
                        oraclePx="80" if a["name"] == "xyz:XYZ100" else "100",
                        prevDayPx="95",
                        dayNtlVlm=CTX.get(dex, {}).get(a["name"], "0"),
                        funding="0.00001",
                    )
                    for a in meta["universe"]
                ],
            ]
        if kind == "spotMetaAndAssetCtxs":
            return [SPOT, [dict(coin="PURR/USDC", markPx="0.2", dayNtlVlm="9")]]
        if kind == "l2Book":
            return dict(
                levels=[[dict(px="99", sz="1", n=1)], [dict(px="101", sz="2", n=1)]]
            )
        if kind == "candleSnapshot":
            start = params["req"]["startTime"]
            days = [start + DAY * i for i in (0, 1, 3)]  # One day missing.
            return [
                dict(
                    t=t, T=t + DAY - 1, o="1", h="2", l="1", c="2", v="0" if i else "5"
                )
                for i, t in enumerate(days)
            ]
        if kind == "fundingHistory":
            return [
                dict(time=NOW - 3_600_000, fundingRate="0.00002", premium="0"),
                dict(time=NOW, fundingRate="0.00004", premium="0"),
            ]
        raise AssertionError(kind)

    markets._cache.clear()
    monkeypatch.setattr(hyperliquid, "info", info)
    yield calls
    markets._cache.clear()


def test_find_ranks_live_markets_across_dexes(venue):
    found = markets.find("nvda")
    coins = [m["coin"] for m in found["matches"]]
    assert coins == ["xyz:NVDA", "thin:NVDA"]
    assert found["delistedMatches"] == 1
    assert found["matches"][1]["isolatedOnly"] is True
    assert found["matches"][0]["change24hPct"] == 5.26
    assert markets.find("PEPE")["matches"][0]["coin"] == "kPEPE"
    assert markets.find("purr")["matches"][0]["kind"] == "spot"
    # The directory is fetched once and reused.
    assert sum(kind == "allPerpMetas" for kind, _ in venue) == 1


def test_no_live_match_is_an_answer_and_a_delisted_market_a_venue_limit(venue):
    # 3100: find_market for ANT failed. The directory answered, so it is a result.
    missing = markets.find("Anthropic")
    assert missing["matches"] == [] and missing["moreMatches"] == 0
    assert "no live market for Anthropic" in missing["note"]
    old = markets.find("old:NVDA")
    assert old["matches"] == [] and old["delistedMatches"] == 1
    with pytest.raises(VenueUnsupported, match="delisted"):
        markets.market("old:NVDA")


def test_market_reports_spread_and_oracle_gap(venue):
    m = markets.market("xyz:XYZ100")
    assert m["spreadBps"] == 200.0
    assert m["markOracleGapPct"] == 25.0
    assert m["dex"] == "xyz" and m["collateral"] == "USDC"


def test_candles_report_gaps_instead_of_failing(venue):
    c = markets.candles("ETH", "1d", 4)
    q = c["quality"]
    assert q["returned"] == 3 and q["gapCount"] == 1
    assert q["zeroVolumeBars"] == 2
    assert c["candles"][0]["t"].endswith("Z")


def test_funding_is_perp_only(venue):
    f = markets.funding("BTC", 2)
    assert f["samples"] == 2 and f["annualizedPct"] == 26.28
    with pytest.raises(VenueUnsupported):
        markets.funding("PURR/USDC")


def test_rate_limit_is_reported_as_temporary(monkeypatch):
    def limited(kind, **params):
        request = httpx.Request("POST", "https://example.test")
        raise httpx.HTTPStatusError(
            "limited", request=request, response=httpx.Response(429, request=request)
        )

    markets._cache.clear()
    monkeypatch.setattr(hyperliquid, "info", limited)
    with pytest.raises(Unavailable, match="rate limit"):
        markets.find("BTC")


def test_orders_separate_venue_gaps_from_product_gaps(venue):
    from app.errors import NotBuilt
    from app.execution import testnet as t

    with pytest.raises(NotBuilt, match="Spot"):
        t.perp("PURR/USDC")
    with pytest.raises(NotBuilt, match="isolated"):
        t.perp("thin:NVDA")
    with pytest.raises(VenueUnsupported):
        t.perp("Anthropic")
    assert t.perp("xyz:NVDA")["dex"] == "xyz"


def test_independent_public_reads_overlap(venue, monkeypatch):
    read = hyperliquid.info
    pair = Barrier(2, timeout=2)

    def paired(*args, **kwargs):
        pair.wait()
        return read(*args, **kwargs)

    monkeypatch.setattr(hyperliquid, "info", paired)
    # Directory, top of book with prices, then two distinct builder dexes.
    assert markets.market("ETH")["markPx"] == "100"
    assert markets.find("NVDA")["matches"][0]["coin"] == "xyz:NVDA"
    assert len(venue) == 6


def test_perp_ticker_does_not_hide_usdc_pair(venue, monkeypatch):
    monkeypatch.setitem(
        SPOT, "tokens", SPOT["tokens"] + [dict(name="ETH", index=3455, szDecimals=4)]
    )
    monkeypatch.setitem(
        SPOT,
        "universe",
        SPOT["universe"] + [dict(name="@99", index=99, tokens=[3455, 0])],
    )
    assert {r["coin"] for r in markets.find("ETH")["matches"]} == {"@99", "ETH"}
    (pair,) = markets.find("ETH/USDC")["matches"]
    assert pair["coin"] == "@99" and pair["baseToken"] == 3455 and pair["index"] == 99
