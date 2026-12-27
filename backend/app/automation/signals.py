"""Fixed public sources only. No arbitrary URLs or credentials in model output."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from app import public_access
from app.database import ROOT
from app.market import hyperliquid, market_data, markets


def quote(symbol):
    """Hyperliquid Testnet mid for an exact coin, otherwise Yahoo's latest price."""
    row = markets.venue(symbol)
    if row:
        return str(markets.mid(row)), "Hyperliquid Testnet · mid"
    return market_data.latest(symbol)


def x_token(owner):
    if public_access.enabled():
        return None
    path = ROOT / ".local/x-tokens.json"
    if path.is_file() and not path.stat().st_mode & 0o077:
        return json.loads(path.read_text()).get(str(owner))
    return None


def headlines(query, source, owner=None):
    if source == "X":
        token = x_token(owner)
        if not token:
            raise ValueError("X authorization required")
        response = httpx.get(
            "https://api.x.com/2/tweets/search/recent",
            headers={"Authorization": "Bearer " + token},
            params={"query": query, "max_results": 10, "tweet.fields": "created_at"},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        if data.get("errors"):
            raise ValueError("X search unavailable")
        return [
            dict(
                title=x["text"][:200],
                url="https://x.com/i/status/" + x["id"],
                date=x["created_at"],
            )
            for x in data.get("data", [])
        ]
    if source == "Hacker News":
        response = httpx.get(
            "https://hn.algolia.com/api/v1/search_by_date",
            params={"query": query, "tags": "story", "hitsPerPage": 10},
            timeout=10,
        )
        response.raise_for_status()
        rows = [
            (
                x["title"],
                "https://news.ycombinator.com/item?id=" + x["objectID"],
                x["created_at"],
            )
            for x in response.json()["hits"]
        ]
    else:
        response = httpx.get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": query, "newsCount": 10, "quotesCount": 0},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        response.raise_for_status()
        rows = [
            (
                x["title"],
                x["link"],
                datetime.fromtimestamp(x["providerPublishTime"], UTC).isoformat(),
            )
            for x in response.json()["news"]
        ]
    unique = {}
    for title, url, stamp in rows:
        if title and url and urlsplit(url).scheme == "https":
            unique[url] = {"title": title[:200], "url": url, "date": stamp}
    return list(unique.values())


def evaluate(job):
    p = job["spec"]
    previous = job["result"]
    if job["kind"] == "alert":
        price, source = quote(p["symbol"])
        threshold = Decimal(str(p["threshold"]))
        result = dict(price=price, source=source)
        value = Decimal(price)
        if p.get("basis") == "utc_open":
            now = datetime.now(UTC)
            start = int(
                now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
                * 1000
            )
            candles = hyperliquid.info(
                "candleSnapshot",
                req=dict(
                    coin=p["symbol"],
                    interval="1d",
                    startTime=start,
                    endTime=int(now.timestamp() * 1000),
                ),
            )
            opening = Decimal(next(x["o"] for x in candles if x["t"] == start))
            if not opening.is_finite() or opening <= 0:
                raise ValueError("No valid opening price")
            value = (value - opening) * 100 / opening
            result.update(
                change=str(value), opening=str(opening), day=now.date().isoformat()
            )
            if p["direction"] == "below":
                threshold = -threshold
        hit = value >= threshold if p["direction"] == "above" else value <= threshold
        result["hit"] = hit
        fresh = not previous.get("hit") or previous.get("day") != result.get("day")
        title = f"{p['symbol']} · {price} USD" if hit and fresh else None
        return result, title, result
    items = headlines(p["query"], p["source"], job["owner"])
    seen = previous.get("seen", [])
    new = [x for x in items if x["url"] not in seen]
    report = dict(items=items, source=p["source"], newCount=len(new))
    title = f"{p['query']} · {len(new)} new / {len(items)} results"
    return (
        {**report, "seen": list(dict.fromkeys([x["url"] for x in items] + seen))[:100]},
        title,
        report,
    )
