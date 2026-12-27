"""Allow-listed Agent tools.

Public market reads are model tools: their results return to the model. Account and
record reads are rendered by the host only. Writes return human review cards.
"""

from . import market_data, orders, signals, strategies, testnet, work
from .database import connect
from .errors import Conflict, Unavailable

MAX_CLOSES = 30


def quote(symbol):
    price, source = signals.quote(symbol)
    return {"symbol": symbol, "price": price, "source": source}


def daily_closes(symbol, sessions=10):
    bars = market_data.history(symbol)[-max(1, min(sessions, MAX_CLOSES)) :]
    return {
        "symbol": symbol,
        "source": "Yahoo Finance · completed daily bars",
        "bars": [
            {"day": b.day.isoformat(), "open": str(b.opening), "close": str(b.close)}
            for b in bars
        ],
    }


def read_text(data):
    """A host-written line for a price read, shown when model wording is not."""
    if "price" in data:
        return f"{data['symbol']} · {data['price']} USD · {data['source']}"
    if data.get("markPx") and "coin" in data:
        return f"{data['coin']} · mark {data['markPx']} USD · {data['source']}"
    if "bars" not in data:
        return None
    last = data["bars"][-1] if data["bars"] else None
    if not last:
        return f"{data['symbol']} · no completed bars · {data['source']}"
    close = f"close {last['close']} USD on {last['day']}"
    return f"{data['symbol']} · {close} · {data['source']}"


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


def account_text(data):
    return "\n".join(
        [
            f"Testnet · equity {data['equity']} USD · "
            f"available {data['available']} USD",
            f"{len(data['positions'])} positions · {len(data['orders'])} orders",
            *[
                f"{v['coin']} × {v['szi']} · P&L {v['unrealizedPnl']}"
                for v in data["positions"][:10]
            ],
            *[
                f"#{v['oid']} {v['coin']} {v['side']} {v['sz']} @ {v['limitPx']}"
                for v in data["orders"][:10]
            ],
            *[
                f"Fill #{v['oid']} {v['coin']} {v['dir']} {v['sz']} @ {v['px']}"
                for v in data["fills"][:5]
            ],
        ]
    )


def records_text(owner):
    items = [x for x in overview(owner)["items"] if x["state"] != "draft"]
    return "\n".join(
        f"{x['kind']} · {x['spec'].get('query') or x['spec']['symbol']}"
        f" · {x['state']} · {x['id']}"
        for x in items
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
    if k == "account":
        return {"kind": k, "text": account_text(account(owner))}
    if k == "list":
        return {"kind": k, "text": records_text(owner) or "No active records"}
    if k in {"order", "cancel"}:
        return orders.prepare(owner, a, session)
    if k == "publish":
        target = a.target or latest_experiment(owner, session)
        if not target:
            raise Conflict("Choose a completed experiment")
        return work.public(strategies.prepare(owner, target, a.capital, a.usd, session))
    if k in {"pause", "resume", "run"}:
        return work.public(work.controllable(owner, a.target)) | {"operation": k}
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
        },
        exclude_none=True,
    )
    return work.public(work.add(owner, k, spec, session))
