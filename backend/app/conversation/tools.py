"""Allow-listed Agent tools. No FastAPI here.

Reads return data to the model. Trades pause for review on a card in chat.
"""

import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.automation import signals, strategies, work
from app.contracts import TRADES
from app.conversation.context import facts
from app.database import connect
from app.errors import Conflict, NotFound, Unavailable, VenueUnsupported
from app.execution import orders, testnet
from app.market import alpha_prices, hyperliquid, market_data, markets


def quote(symbol):
    """A Testnet coin's mid; otherwise Alpha Vantage's last close when the host turns
    it on and the market is shut, else Yahoo's latest price, which may be delayed."""
    missed = None
    if alpha_prices.enabled() and not markets.venue(symbol):
        try:
            return {"symbol": symbol} | alpha_prices.quote(symbol)
        except alpha_prices.Fallback as exc:
            missed = exc
    price, source = signals.quote(symbol)
    testnet = source.startswith("Hyperliquid")
    return {
        "symbol": symbol,
        "price": price,
        "source": source,
        "venue": "hyperliquid-testnet" if testnet else "yahoo",
        "priceType": "mid" if testnet else "latest",
    } | alpha_prices.fallback(missed)


def series_name(symbol):
    """An identifier analyze() accepts, for example xyz:NVDA becomes xyz_NVDA."""
    name = re.sub(r"\W", "_", symbol)
    return name if name[0].isalpha() else "s_" + name


def alpha_history(symbol, days):
    data = alpha_prices.bars(symbol, max(1, min(days, 1095)))
    bars = data["bars"]
    return {
        "symbol": symbol,
        "source": data["source"] + " · completed daily bars",
        "venue": alpha_prices.VENUE,
        "zone": data["zone"],
        "seriesName": series_name(symbol),
        "dates": [b[0].isoformat() for b in bars],
        "opens": [float(b[1]) for b in bars],
        "closes": [float(b[4]) for b in bars],
        "droppedRows": data["dropped"][-10:],
    }


def price_history(symbol, days=30, source="auto"):
    """Completed daily bars over a look-back window; rows the source left empty are
    dropped and listed, never filled in. With source auto, Alpha Vantage answers
    first when the host turns it on and Yahoo answers all of it otherwise; yahoo
    and hyperliquid read only that source."""
    missed = None
    if source == "auto" and alpha_prices.enabled():
        try:
            return alpha_history(symbol, days)
        except alpha_prices.Fallback as exc:
            missed = exc
    source = "yahoo" if source == "auto" else source
    data = market_data.series(symbol, source, "skip")
    end = datetime.now(ZoneInfo(data.zone)).date()
    start = end - timedelta(days=max(1, min(days, 1095)))
    bars = [b for b in data.bars if start <= b.day < end]
    if not bars:
        raise market_data.MissingData(f"No {symbol} bars in the last {days} days")
    return {
        "symbol": symbol,
        "source": data.source + " · completed daily bars",
        "venue": "yahoo" if source == "yahoo" else "hyperliquid-testnet",
        "zone": data.zone,
        "seriesName": series_name(symbol),
        "dates": [b.day.isoformat() for b in bars],
        "opens": [float(b.opening) for b in bars],
        "closes": [float(b.close) for b in bars],
        "droppedRows": [d for d in data.skipped if str(start) <= d < str(end)][-10:],
    } | alpha_prices.fallback(missed)


def search_symbols(query):
    """Alpha Vantage's US tickers when the host turns it on, else Yahoo's matches."""
    missed = None
    if alpha_prices.enabled():
        try:
            return alpha_prices.search(query)
        except alpha_prices.Fallback as exc:
            missed = exc
    found = market_data.search(query) | {"venue": "yahoo"}
    return found | alpha_prices.fallback(missed)


HISTORY = {
    "fills": "userFillsByTime",
    "funding_payments": "userFunding",
    "orders": "historicalOrders",
    "open_orders": "frontendOpenOrders",
    "fees": "userFees",
    "portfolio": "portfolio",
}


def testnet_history(owner, kind, days=7, dex=""):
    """Read-only Testnet account history; never signs or changes anything."""
    with connect() as db:
        address = orders.bound(db, owner)
    params = {"user": address}
    if kind in ("fills", "funding_payments"):
        params["startTime"] = int((time.time() - max(1, min(days, 90)) * 86400) * 1000)
    if kind == "open_orders" and dex:
        params["dex"] = dex
    data = hyperliquid.info(HISTORY[kind], **params)
    if isinstance(data, list):
        data = data[-50:]
    return {"source": "Hyperliquid Testnet · " + kind, "kind": kind, "data": data}


def order_status(owner, oid):
    with connect() as db:
        address = orders.bound(db, owner)
    ref = int(oid) if str(oid).isdigit() else oid
    return {
        "source": "Hyperliquid Testnet · order status",
        "data": hyperliquid.info("orderStatus", user=address, oid=ref),
    }


def overview(owner):
    with connect() as db:
        items, events, notifications, count = work.overview(db, owner)
        balances, account = orders.overview(db, owner, items)
    return dict(
        items=[work.public(x) | {"testnet": balances.get(x["id"])} for x in items],
        events=events,
        notifications=notifications,
        unread=count,
        **account,
    )


def account(owner):
    with connect() as db:
        address = orders.bound(db, owner)
    try:
        return testnet.account(address)
    except Exception:
        raise Unavailable("Testnet account unavailable") from None


def account_view(owner):
    data = account(owner)
    return {k: data[k] for k in ("address", "network", "equity", "margin")} | dict(
        available=data["available"],
        positionCount=len(data["positions"]),
        orderCount=len(data["orders"]),
        positions=data["positions"][:20],
        orders=data["orders"][:20],
        fills=data["fills"][:20],
        source="Hyperliquid Testnet · account",
    )


def summary(row):
    """Small result fields only; ledgers stay out of the model context."""
    result = row["result"] or {}
    if "result" in result:
        try:
            return facts(row)
        except (KeyError, TypeError, ZeroDivisionError):
            return {"state": row["state"]}
    return {k: v for k, v in result.items() if k not in {"seen", "items", "curve"}}


def records(owner):
    data = overview(owner)
    return dict(
        source="PingAI workspace",
        wallet=data["address"],
        items=[
            dict(
                id=x["id"],
                kind=x["kind"],
                category=work.category(x["kind"], x["spec"]),
                state=x["state"],
                error=x["error"],
                spec={
                    k: v for k, v in x["spec"].items() if k not in {"code", "checks"}
                },
                result=summary(x),
            )
            for x in data["items"][:40]
        ],
        trades=[
            {k: t[k] for k in ("id", "state", "spec", "result", "strategy")}
            for t in data["trades"][:10]
        ],
        events=[
            {k: e.get(k) for k in ("id", "ref", "kind", "title", "created", "unread")}
            for e in data["events"][:20]
        ],
    )


def experiment(owner, key):
    """One experiment's ledger with dated buys and sells, for "why" questions."""
    row = work.experiments(owner, [key]).get(str(key))
    if not row:
        raise NotFound("No such experiment in this account")
    report = row["result"] or {}
    r = report.get("result") or {}
    dates = {c["day"]: c["date"] for c in r.get("candles", [])}
    return dict(
        source="PingAI experiment ledger",
        id=str(row["id"]),
        state=row["state"],
        plan={k: v for k, v in row["spec"].items() if k != "checks"},
        figures=summary(row),
        data=report.get("data"),
        buys=[b | {"date": dates.get(b["day"])} for b in r.get("fills", [])][-40:],
        sells=[x | {"date": dates.get(x["day"])} for x in r.get("sales", [])][-40:],
        signalsWithoutCash=r.get("skipped"),
        openLots=r.get("open"),
    )


def dispatch(owner, a, session=None, background=False):
    k = a.kind
    if k in TRADES:
        return orders.prepare(owner, a, session)
    if k == "publish":
        target = a.target or work.latest_experiment(owner, session)
        if not target:
            raise Conflict("Choose a completed experiment")
        account = orders.address(owner) if a.executionMode != "simulation" else None
        if a.executionMode == "testnet":
            orders.require_signing(owner, account)
        return work.public(
            strategies.prepare(
                owner, target, a.capital, a.usd, session, account, a.executionMode
            )
        )
    if k in {"pause", "resume", "run", "delete"}:
        row = work.controllable(owner, a.target)
        if k == "delete":
            work.check_delete(row)
        return work.public(row) | {"operation": k}
    if a.basis == "utc_open" and not markets.venue(a.symbol):
        raise VenueUnsupported("UTC-open alerts need an exact Hyperliquid coin")
    # Exact size or explicit margin terms are checked by Execution's tracking review.
    terms = bool(
        k == "alert" and a.side and (a.quantity is not None or a.leverage is not None)
    )
    if k == "alert" and a.side and not terms:
        testnet.perp(a.symbol)  # An attached order must be reviewable when it fires.
    if a.source == "X" and not signals.x_token(owner):
        raise Conflict("X access is not configured. Select an authorized source.")
    spec = a.model_dump(
        mode="json",
        include={
            "symbol",
            "threshold",
            "basis",
            "direction",
            "interval",
            "query",
            "source",
            "dailyAt",
            "zone",
            "side",
            "usd",
            "quantity",
            "leverage",
            "cross",
            "reduce",
            "lasts",
        },
        exclude_none=True,
    )
    if k == "alert" and a.side:
        spec["account"] = orders.address(owner)
        spec.update(testnet.review_authority(owner, spec["account"]))
        if terms:
            # Public binding, signer and precision snapshot. Never signs or writes.
            spec.update(orders.tracking_review(owner, spec))
    if background and not a.side and k in {"task", "alert"}:
        return work.public(work.start_observation(owner, k, spec, session))
    return work.public(work.add(owner, k, spec, session))
