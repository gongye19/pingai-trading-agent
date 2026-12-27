"""Allow-listed Agent tools. No FastAPI here.

Reads return data to the model. Writes only create cards a human must confirm.
"""

from . import market_data, markets, orders, signals, strategies, testnet, work
from .context import facts
from .database import connect
from .errors import Conflict, NotFound, Unavailable, VenueUnsupported

MAX_CLOSES = 30


def quote(symbol):
    price, source = signals.quote(symbol)
    return {"symbol": symbol, "price": price, "source": source}


def daily_closes(symbol, sessions=10):
    data = market_data.series(symbol, "yahoo", "skip")
    bars = data.bars[-max(1, min(sessions, MAX_CLOSES)) :]
    return {
        "symbol": symbol,
        "source": "Yahoo Finance · completed daily bars",
        "zone": data.zone,
        "bars": [
            {"day": b.day.isoformat(), "open": str(b.opening), "close": str(b.close)}
            for b in bars
        ],
        # Rows Yahoo returned empty or inconsistent. A backtest must choose to skip.
        "droppedRows": data.skipped[-10:],
    }


def overview(owner):
    with connect() as db:
        items = db.execute(
            """SELECT * FROM work_items WHERE owner=%s AND kind<>'experiment'
            ORDER BY created DESC LIMIT 200""",
            (owner,),
        ).fetchall()
        trades = db.execute(
            "SELECT * FROM trade_requests WHERE owner=%s ORDER BY "
            "created DESC LIMIT 50",
            (owner,),
        ).fetchall()
        events = db.execute(
            "SELECT * FROM work_events WHERE owner=%s ORDER BY id DESC LIMIT 100",
            (owner,),
        ).fetchall()
        wallet = db.execute(
            "SELECT address FROM testnet_accounts WHERE owner=%s", (owner,)
        ).fetchone()
        balances = orders.positions(db, owner, wallet and wallet["address"], items)
        count = db.execute(
            "SELECT count(*) AS n FROM work_events WHERE owner=%s AND unread", (owner,)
        ).fetchone()["n"]
    return dict(
        items=[work.public(x) | {"testnet": balances.get(x["id"])} for x in items],
        trades=[orders.public(x) for x in trades],
        events=events,
        unread=count,
        address=wallet and wallet["address"],
        signing=bool(wallet and testnet.credentials(owner, wallet["address"])),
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
            {k: e.get(k) for k in ("id", "kind", "title", "created", "unread")}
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


def latest_experiment(owner, session):
    if not session:
        return None
    with connect() as db:
        row = db.execute(
            """SELECT id FROM work_items WHERE owner=%s AND session_id=%s
            AND kind='experiment' AND state='completed'
            ORDER BY created DESC LIMIT 1""",
            (owner, session),
        ).fetchone()
    return row and row["id"]


def dispatch(owner, a, session=None):
    k = a.kind
    if k in {"order", "cancel"}:
        return orders.prepare(owner, a, session)
    if k == "publish":
        target = a.target or latest_experiment(owner, session)
        if not target:
            raise Conflict("Choose a completed experiment")
        return work.public(strategies.prepare(owner, target, a.capital, a.usd, session))
    if k in {"pause", "resume", "run"}:
        return work.public(work.controllable(owner, a.target)) | {"operation": k}
    if a.basis == "utc_open" and not markets.venue(a.symbol):
        raise VenueUnsupported("UTC-open alerts need an exact Hyperliquid coin")
    if k == "alert" and a.side:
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
            "reduce",
        },
        exclude_none=True,
    )
    return work.public(work.add(owner, k, spec, session))
