"""Hyperliquid Testnet market directory and public reads. Read-only, never signs.

The directory covers the main perp dex, every builder-deployed (HIP-3) perp dex and
spot pairs, so tradability comes from the venue instead of a fixed symbol list.
"""

import time
from concurrent.futures import ThreadPoolExecutor, wait
from decimal import Decimal, InvalidOperation
from functools import partial
from itertools import pairwise
from threading import Lock

import httpx

from app.errors import Invalid, Unavailable, VenueUnsupported
from app.market import hyperliquid

SOURCE = "Hyperliquid Testnet"
INTERVALS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
    "1w": 604800,
}
MAX_BARS = 500
MAX_MATCHES = 6
MAX_DEXES = 12  # Each live-context read costs 20 of 1200 weight per minute.
_cache: dict[str, tuple[float, object]] = {}
_loading: dict[str, Lock] = {}
_lock = Lock()
# Submit only leaf reads of public market data, never account or signing calls.
_public_reads = ThreadPoolExecutor(max_workers=4, thread_name_prefix="market")


def together(*jobs):
    """Bound parallelism across requests and preserve result & exception order."""
    if len(jobs) == 1:
        return [jobs[0]()]
    futures = [_public_reads.submit(job) for job in jobs]
    wait(futures)
    return [f.result() for f in futures]


def call(kind, **params):
    try:
        return hyperliquid.info(kind, **params)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise Unavailable(SOURCE + " rate limit. Retry in about a minute.") from exc
        raise Unavailable(SOURCE + " returned an error") from exc
    except httpx.HTTPError as exc:
        raise Unavailable(SOURCE + " unreachable") from exc


def cached(key, seconds, load):
    """A fresh value, loaded once even when several callers miss at the same time."""
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        gate = _loading.setdefault(key, Lock())
    with gate:
        now = time.monotonic()
        with _lock:
            hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
        value = load()
        with _lock:
            _cache[key] = (now + seconds, value)
        return value


def number(value):
    try:
        out = Decimal(str(value))
    except (InvalidOperation, TypeError):
        return None
    return out if out.is_finite() else None


def pct(new, old, places=2):
    if new is None or not old:
        return None
    return round(float((new - old) * 100 / old), places)


def iso(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))


def spot_rows(spot):
    """Token indices are sparse. Pair indices are a separate namespace."""
    tokens = {t["index"]: t for t in spot["tokens"]}
    for pair in spot["universe"]:
        base, quote = (tokens.get(i, {}) for i in pair["tokens"])
        yield dict(
            coin=pair["name"],
            base=base.get("name", ""),
            quote=quote.get("name", ""),
            kind="spot",
            dex="spot",
            szDecimals=base.get("szDecimals"),
            canonical=bool(pair.get("isCanonical")),
            delisted=bool(pair.get("isDelisted")),
            index=pair.get("index"),
            baseToken=base.get("index"),
            quoteToken=quote.get("index"),
        )


def directory():
    """Every listed market, refreshed every 10 minutes with two independent requests."""

    def load():
        metas, spot = together(partial(call, "allPerpMetas"), partial(call, "spotMeta"))
        tokens = {t["index"]: t for t in spot["tokens"]}
        rows = []
        for meta in metas:
            token = tokens.get(meta.get("collateralToken", 0), {})
            for a in meta["universe"]:
                coin = a["name"]
                dex, _, base = coin.rpartition(":")
                rows.append(
                    dict(
                        coin=coin,
                        base=base,
                        kind="perp",
                        dex=dex or "main",
                        collateral=token.get("name", "USDC"),
                        maxLeverage=a.get("maxLeverage"),
                        szDecimals=a["szDecimals"],
                        isolatedOnly=bool(
                            a.get("onlyIsolated")
                            or a.get("marginMode") in {"strictIsolated", "noCross"}
                        ),
                        delisted=bool(a.get("isDelisted")),
                    )
                )
        rows.extend(spot_rows(spot))
        return rows

    return cached("directory", 600, load)


def contexts(dex):
    """Live mark, oracle, funding and volume for one dex, kept for 30 seconds."""

    def load():
        if dex == "spot":
            _, ctxs = call("spotMetaAndAssetCtxs")
            return {c["coin"]: c for c in ctxs}
        meta, ctxs = call("metaAndAssetCtxs", **({} if dex == "main" else {"dex": dex}))
        return {a["name"]: c for a, c in zip(meta["universe"], ctxs, strict=False)}

    return cached("ctx:" + dex, 30, load)


def lookup(coin):
    key = coin.strip()
    row = next((r for r in directory() if r["coin"] == key), None)
    if not row:
        row = next((r for r in directory() if r["coin"].upper() == key.upper()), None)
    if not row:
        raise VenueUnsupported(
            f"{SOURCE} has no market named {key}. Call find_market first."
        )
    if row["delisted"]:
        raise VenueUnsupported(f"{row['coin']} is delisted on {SOURCE}")
    return row


def venue(symbol):
    """The live market row for an exact Hyperliquid coin, or None for other tickers."""
    try:
        return lookup(symbol)
    except VenueUnsupported:
        return None


def mid(row):
    params = {} if row["dex"] in {"main", "spot"} else {"dex": row["dex"]}
    value = number(call("allMids", **params).get(row["coin"]))
    if not value or value <= 0:
        raise Unavailable(f"No {SOURCE} mid for {row['coin']}")
    return value


def live(row, snapshot):
    ctx = snapshot.get(row["coin"], {})
    mark = number(ctx.get("markPx"))
    return dict(
        markPx=ctx.get("markPx"),
        oraclePx=ctx.get("oraclePx"),
        midPx=ctx.get("midPx"),
        change24hPct=pct(mark, number(ctx.get("prevDayPx"))),
        dayVolumeUsd=ctx.get("dayNtlVlm"),
        openInterest=ctx.get("openInterest"),
        fundingHourly=ctx.get("funding"),
    )


def find(query):
    """Markets whose ticker matches, most traded first, so the agent can choose."""
    q = query.strip().upper()
    if not q or len(q) > 40:
        raise Invalid("Give a ticker or market name")
    rows = directory()
    exact = [r for r in rows if r["coin"].upper() == q]
    named = [r for r in rows if r["base"].upper() in {q, "K" + q}]
    loose = [r for r in rows if len(q) >= 3 and q in r["base"].upper()]
    # An exact perp ticker must not hide a listed spot pair of the same name.
    pairs = [
        r
        for r in rows
        if r["kind"] == "spot" and (r["base"] + "/" + r["quote"]).upper() == q
    ]
    matches = pairs or (
        exact + [r for r in named if r["kind"] == "spot"] if exact else named or loose
    )
    active = [r for r in matches if not r["delisted"]]
    searched = dict(
        perps=sum(r["kind"] == "perp" for r in rows),
        spot=sum(r["kind"] == "spot" for r in rows),
    )
    if not active:
        # The directory answered: nothing live by this name is a result, not a failure.
        return dict(
            query=query.strip(),
            source=SOURCE,
            matches=[],
            moreMatches=0,
            delistedMatches=len(matches),
            searched=searched,
            note=f"{SOURCE} lists no live market for {query.strip()}. It can still "
            "be researched or tested as simulated.",
        )
    dexes = list(dict.fromkeys(r["dex"] for r in active))[:MAX_DEXES]
    snapshots = together(*(partial(contexts, dex) for dex in dexes))
    by_dex = dict(zip(dexes, snapshots, strict=True))
    enriched = [r | live(r, by_dex[r["dex"]]) for r in active if r["dex"] in by_dex]
    enriched.sort(key=lambda r: number(r["dayVolumeUsd"]) or 0, reverse=True)
    return dict(
        query=query.strip(),
        source=SOURCE,
        matches=enriched[:MAX_MATCHES],
        moreMatches=max(0, len(active) - MAX_MATCHES),
        delistedMatches=len(matches) - len(active),
        searched=searched,
    )


def market(coin):
    """Tradability details plus mark, oracle, top of book and their gaps."""
    row = lookup(coin)
    levels, snapshot = together(
        partial(call, "l2Book", coin=row["coin"]), partial(contexts, row["dex"])
    )
    book = levels.get("levels") or [[], []]
    bid = number(book[0][0]["px"]) if book[0] else None
    ask = number(book[1][0]["px"]) if len(book) > 1 and book[1] else None
    data = row | live(row, snapshot)
    mid = (bid + ask) / 2 if bid and ask else None
    return data | dict(
        bid=str(bid) if bid else None,
        ask=str(ask) if ask else None,
        spreadBps=round(float((ask - bid) / mid * 10000), 1) if mid else None,
        markOracleGapPct=pct(number(data["markPx"]), number(data["oraclePx"])),
        asOf=iso(time.time() * 1000),
        source=SOURCE,
    )


def candles(coin, interval="1d", bars=30):
    """Recent candles plus what is missing, so the caller decides how to use them."""
    row = lookup(coin)
    step = INTERVALS[interval] * 1000
    count = max(1, min(int(bars), MAX_BARS))
    now = int(time.time() * 1000)
    data = call(
        "candleSnapshot",
        req=dict(
            coin=row["coin"],
            interval=interval,
            startTime=now - step * count,
            endTime=now,
        ),
    )
    data = sorted(data, key=lambda c: c["t"])[-count:]
    gaps = [iso(b["t"]) for a, b in pairwise(data) if b["t"] - a["t"] > step]
    return dict(
        coin=row["coin"],
        interval=interval,
        source=SOURCE + " · candleSnapshot",
        candles=[
            dict(
                t=iso(c["t"]),
                open=c["o"],
                high=c["h"],
                low=c["l"],
                close=c["c"],
                volume=c["v"],
            )
            for c in data
        ],
        quality=dict(
            requested=count,
            returned=len(data),
            gapCount=len(gaps),
            gapsBefore=gaps[:10],
            lastBarIncomplete=bool(data) and data[-1]["T"] > now,
            zeroVolumeBars=sum(number(c["v"]) == 0 for c in data),
        ),
    )


def funding(coin, hours=72):
    """Hourly funding history. Positive rates mean longs pay shorts."""
    row = lookup(coin)
    if row["kind"] != "perp":
        raise VenueUnsupported("Spot markets have no funding")
    hours = max(1, min(int(hours), 24 * 30))
    start = int(time.time() * 1000) - hours * 3_600_000
    data = call("fundingHistory", coin=row["coin"], startTime=start)
    rates = [r for r in (number(x["fundingRate"]) for x in data) if r is not None]
    average = sum(rates) / len(rates) if rates else None
    return dict(
        coin=row["coin"],
        source=SOURCE + " · fundingHistory",
        hours=hours,
        samples=len(rates),
        averageHourly=str(round(average, 10)) if average is not None else None,
        annualizedPct=round(float(average * 24 * 365 * 100), 2) if average else None,
        recent=[
            dict(t=iso(x["time"]), rate=x["fundingRate"], premium=x.get("premium"))
            for x in data[-24:]
        ],
    )


def book(coin, depth=10):
    """Resting bids and asks, best first."""
    row = lookup(coin)
    depth = max(1, min(int(depth), 20))
    levels = call("l2Book", coin=row["coin"]).get("levels") or [[], []]
    side = [[dict(px=x["px"], size=x["sz"], orders=x["n"]) for x in s] for s in levels]
    return dict(
        coin=row["coin"],
        source=SOURCE + " · l2Book",
        bids=side[0][:depth],
        asks=side[1][:depth] if len(side) > 1 else [],
        asOf=iso(time.time() * 1000),
    )
