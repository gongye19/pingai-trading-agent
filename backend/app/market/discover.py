"""Public listings and news for the watchlist: GET /market/symbols and /market/news.

Plain tickers only; hl:<coin> markets stay on /market/search. A local host with
Alpha Vantage prices on asks it first for listings, and with Premium for news;
Yahoo Finance answers when it is off, refuses, is rate limited, fails or has
nothing, and fallbackReason says why. One answer never mixes the two. Every
article links an https original and none is dated after now.
"""

import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.automation import alpha_vantage
from app.contracts import CRYPTO
from app.errors import Invalid, NotFound, Problem, Unavailable
from app.market import alpha_prices, market_data
from app.market.quotes import TICKER

router = APIRouter()
RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline"
TIMEOUT = httpx.Timeout(4.0, connect=2.0)
LARGEST = 512 * 1024  # Bytes of a Yahoo feed read at most.
ROWS = 20
KEEP = {"search": 600, "news": 300}
# A company name or ticker; never an address, a URL or a Testnet market.
QUERY = re.compile(r"^[\w .,&'()+-]{1,40}$")
# Yahoo listings a chart can show: other types and foreign suffixes are left out.
TYPES = {"EQUITY", "ETF", "INDEX", "CRYPTOCURRENCY", "MUTUALFUND"}
Venue = Literal["alpha-vantage", "yahoo"]


class Listing(BaseModel):
    symbol: str  # As a chart reads it: BRK-B, BTC-USD, ^NDX.
    name: str
    type: str | None = None  # The source's own word: Equity, ETF, CRYPTOCURRENCY...


class Symbols(BaseModel):
    source: str
    venue: Venue
    # Why Alpha Vantage did not answer: no_access, limit, unavailable,
    # unsupported_symbol or no_data. Null when it answered or is not used here.
    fallbackReason: str | None = None
    results: list[Listing]


class Article(BaseModel):
    title: str
    url: str  # The https original.
    publisher: str
    # With its offset. Alpha Vantage sends no zone; its time is read as UTC.
    published: datetime


class News(BaseModel):
    symbol: str  # As requested, upper case: BTC and BTC-USD stay as sent.
    source: str
    venue: Venue
    fallbackReason: str | None = None
    results: list[Article]


def failed(exc):
    """The fallback reason a refusal stands for."""
    if isinstance(exc, alpha_prices.Fallback):
        return exc.reason
    if reason := getattr(exc, "reason", None):
        return reason
    return "no_data" if isinstance(exc, NotFound) else "unavailable"


def listed(matches, yahoo):
    """Chartable rows, each symbol once. A stock under a coin's ticker (BTC) is
    left out: the watchlist would chart the coin instead."""
    rows, seen = [], set()
    for match in matches:
        symbol = str(match.get("symbol") or "").strip().upper()
        kind = str(match.get("type") or "").strip()
        crypto = kind.upper() == "CRYPTOCURRENCY"
        if yahoo and (kind.upper() not in TYPES or "." in symbol):
            continue  # NVD.DE, 7203.T: listings outside the US.
        if not yahoo:
            symbol = symbol.replace(".", "-")  # BRK.B is BRK-B to a chart.
        base = symbol.removesuffix("-USD")
        if not TICKER.match(symbol) or "=" in symbol or symbol in seen:
            continue
        if crypto and not symbol.endswith("-USD"):
            continue  # Only coins priced in dollars.
        if not crypto and base in CRYPTO:
            continue
        seen.add(symbol)
        name = " ".join(str(match.get("name") or "").split())[:120] or symbol
        rows.append(Listing(symbol=symbol, name=name, type=kind or None))
    return rows[:ROWS]


def yahoo_search(text):
    def load():
        try:
            return market_data.search(text)
        except Problem:
            raise alpha_prices.Fallback(
                "unavailable", "Yahoo Finance search unavailable"
            ) from None

    key = f"yahoo:SEARCH:{text.casefold()}"
    return alpha_prices.remembered(key, KEEP["search"], load, lists=True)


def symbols(q):
    text = " ".join(str(q).split())
    if not QUERY.fullmatch(text):
        raise Invalid(
            "Search by company name or ticker; Testnet markets use market/search"
        )
    missed, answered = None, False
    alpha = f"{alpha_prices.SOURCE} · SYMBOL_SEARCH"
    if alpha_prices.enabled():
        try:
            rows = listed(alpha_prices.search(text)["matches"], yahoo=False)
        except alpha_prices.Empty:
            missed, answered = "no_data", True
        except alpha_prices.Fallback as exc:
            missed = exc.reason
        else:
            if rows:
                return Symbols(source=alpha, venue="alpha-vantage", results=rows)
            missed, answered = "no_data", True
    try:
        found = yahoo_search(text)
    except alpha_prices.Fallback:
        # Alpha Vantage's good answer of nothing stands; two failures do not.
        if answered:
            return Symbols(source=alpha, venue="alpha-vantage", results=[])
        raise Unavailable("No listing source answered") from None
    return Symbols(
        source="Yahoo Finance search",
        venue="yahoo",
        fallbackReason=missed,
        results=listed(found.get("matches") or [], yahoo=True),
    )


def link(raw):
    """An https address with a host and nothing hidden in it, else None."""
    url = str(raw or "").strip()
    if not url or len(url) > 2048 or any(c.isspace() or ord(c) < 32 for c in url):
        return None
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises on a malformed port.
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme != "https" or not host or parts.username:
        return None
    return url


def article(title, url, publisher, when, now):
    """A row with a title, an https original and a zoned time no later than now."""
    title = " ".join(str(title or "").split())[:200]
    url = link(url)
    if not title or not url or when is None or when.tzinfo is None or when > now:
        return None
    publisher = " ".join(str(publisher or "").split())[:80]
    return Article(title=title, url=url, publisher=publisher, published=when)


def coin(symbol):
    base = symbol.removesuffix("-USD")
    return base if base in CRYPTO else None


def alpha_news(symbol, now):
    """Alpha Vantage articles about the ticker or coin, newest first."""
    name = coin(symbol)
    if not name and not (symbol.isascii() and symbol.isalpha() and len(symbol) <= 5):
        raise alpha_prices.Fallback("unsupported_symbol", "Not a plain US ticker.")
    ticker = f"CRYPTO:{name}" if name else symbol

    def load():
        try:
            return alpha_vantage.news(ticker, limit=ROWS)
        except NotFound:  # A readable article list with nothing for this ticker.
            return {"source": f"{alpha_vantage.SOURCE} · NEWS_SENTIMENT", "results": []}
        except Problem as exc:
            raise alpha_prices.Fallback(failed(exc), exc.detail) from None

    # Callers together ask once, and a failure is answered from memory briefly.
    found = alpha_prices.remembered(f"alpha:NEWS:{ticker}", KEEP["news"], load, True)
    rows = []
    for item in found.get("results") or []:
        try:
            when = datetime.fromisoformat(str(item.get("published"))).replace(
                tzinfo=UTC
            )
        except ValueError:
            continue
        title, url = item.get("title"), item.get("url")
        if row := article(title, url, item.get("publisher"), when, now):
            rows.append(row)
    return found["source"], rows


def feed(symbol):
    """Yahoo Finance's RSS headlines for a symbol, as plain rows."""
    try:
        response = httpx.get(
            RSS,
            params={"s": symbol, "region": "US", "lang": "en-US"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=TIMEOUT,
            follow_redirects=False,
        )
    except httpx.HTTPError:
        raise alpha_prices.Fallback(
            "unavailable", "Yahoo Finance news unreachable"
        ) from None
    body = response.content
    if response.status_code != 200 or len(body) > LARGEST:
        raise alpha_prices.Fallback("unavailable", "Yahoo Finance news unavailable")
    # No document type or entity: nothing in the feed expands or reaches out.
    if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        raise alpha_prices.Fallback("no_data", "Yahoo Finance news is unreadable")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        raise alpha_prices.Fallback(
            "no_data", "Yahoo Finance news is unreadable"
        ) from None
    # A feed about another symbol (Yahoo! Finance: MSFT News) has nothing for this.
    channel = root.find("channel")
    title = channel.findtext("title") if channel is not None else None
    home = channel.findtext("link") if channel is not None else None
    named = re.search(r"Yahoo! Finance: (\S+) News", title or "")
    page = re.search(r"/quote/([^/?#]+)|[?&]s=([^&#]+)", home or "")
    names = [named and named[1], page and (page[1] or page[2])]
    if any(n and unquote(n).upper() != symbol.upper() for n in names):
        return []
    rows = []
    for item in root.iter("item"):
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError, IndexError):
            continue
        rows.append(
            {
                "title": item.findtext("title"),
                "url": item.findtext("link"),
                "publisher": item.findtext("source") or "Yahoo Finance",
                "published": when.isoformat(),
            }
        )
    return rows


def yahoo_news(symbol, now):
    name = coin(symbol)
    asked = f"{name}-USD" if name else symbol
    key = f"yahoo:NEWS:{asked}"
    found = alpha_prices.remembered(key, KEEP["news"], lambda: feed(asked), lists=True)
    rows = []
    for item in found:
        when = datetime.fromisoformat(item["published"])
        if row := article(item["title"], item["url"], item["publisher"], when, now):
            rows.append(row)
    return rows


def newest(rows):
    unique = {}
    for row in sorted(rows, key=lambda r: r.published, reverse=True):
        unique.setdefault(row.url, row)
    return list(unique.values())[:ROWS]


def news(symbol):
    asked = str(symbol).strip().upper()
    if asked.startswith("HL:") or not TICKER.fullmatch(asked):
        raise Invalid("Use a plain ticker such as NVDA or BTC; not a Testnet market")
    now = datetime.now(UTC)
    missed, answered = None, None
    if alpha_prices.enabled():
        if alpha_vantage.premium() and alpha_vantage.mode() == "full":
            try:
                source, rows = alpha_news(asked, now)
            except (alpha_prices.Fallback, Problem) as exc:
                missed = failed(exc)
            else:
                if rows := newest(rows):
                    return News(
                        symbol=asked,
                        source=source,
                        venue="alpha-vantage",
                        results=rows,
                    )
                missed, answered = "no_data", source
        else:
            missed = "no_access"
    try:
        rows = yahoo_news(asked, now)
    except alpha_prices.Fallback:
        # Alpha Vantage's good answer of nothing stands; two failures do not.
        if answered:
            return News(
                symbol=asked, source=answered, venue="alpha-vantage", results=[]
            )
        raise Unavailable("No news source answered") from None
    return News(
        symbol=asked,
        source="Yahoo Finance · RSS headlines",
        venue="yahoo",
        fallbackReason=missed,
        results=newest(rows),
    )


@router.get("/market/symbols")
def market_symbols(q: Annotated[str, Query(min_length=1, max_length=40)]) -> Symbols:
    """Public listings matching a company name or ticker, for the watchlist: US
    stocks and ETFs, and USD crypto from Yahoo. A local host with
    ALPHA_VANTAGE_PRICES=1 asks Alpha Vantage first (venue alpha-vantage); otherwise,
    or when it refuses, fails or has no US match, Yahoo Finance answers (venue
    yahoo, fallbackReason no_access, limit, unavailable or no_data when Alpha
    Vantage was tried). Each symbol appears once, as a chart reads it (BRK-B); a
    stock under a coin's ticker such as BTC is left out. hl:<coin> markets use
    market/search. Returns 200 with empty results when nothing matches, 422 for
    other characters, 503 when no source answered."""
    return symbols(q)


@router.get("/market/news")
def market_news(symbol: Annotated[str, Query(min_length=1, max_length=20)]) -> News:
    """Recent articles for one plain ticker (NVDA, SPY) or coin (BTC, BTC-USD),
    newest first, at most 20, each with an https original and a zoned time no later
    than now. A local host with Alpha Vantage Premium asks NEWS_SENTIMENT first,
    keeping only articles tagged with this ticker (CRYPTO:BTC for a coin); its
    times carry no zone and are read as UTC. Otherwise, or when it refuses, fails
    or has nothing, Yahoo Finance RSS headlines answer, with fallbackReason as for
    market/symbols. Returns 200 with empty results when there are none, 422 for an
    hl: market or other characters, 503 when no source answered."""
    return news(symbol)
