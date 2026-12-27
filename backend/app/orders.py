"""Testnet-only two-phase requests. An ambiguous response is never resubmitted."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

from psycopg.types.json import Jsonb

from . import testnet, work
from .contracts import Action
from .database import connect
from .errors import Conflict, Forbidden, Problem


def bound(db, owner):
    row = db.execute(
        "SELECT address FROM testnet_accounts WHERE owner=%s", (owner,)
    ).fetchone()
    if not row:
        raise Conflict("Connect a Testnet public address under Trading accounts.")
    return row["address"]


def bind(owner, address):
    """Store or clear the public Testnet address. It never grants signing authority."""
    with connect() as db:
        db.execute("DELETE FROM testnet_accounts WHERE owner=%s", (owner,))
        if address:
            db.execute(
                "INSERT INTO testnet_accounts(owner,address) VALUES(%s,%s)",
                (owner, address.lower()),
            )
        work.event(
            db,
            owner,
            owner,
            "account",
            "Testnet address connected" if address else "Testnet disconnected",
        )


def positions(db, owner, address, jobs):
    """Cash flows from this strategy's Testnet fills only, never other wallet trades."""
    indexed = {j["id"]: j for j in jobs if j["kind"] == "strategy"}
    if not address or not indexed:
        return {}
    rows = db.execute(
        """SELECT strategy_id,draft,receipt,state,created
        FROM trade_requests WHERE owner=%s AND address=%s AND strategy_id=ANY(%s)
        ORDER BY created""",
        (owner, address, list(indexed)),
    ).fetchall()
    balances = {}
    for row in rows:
        key = row["strategy_id"]
        job = indexed[key]
        data = balances.setdefault(
            key, dict(quantity=D(0), cash=D(0), due=D(0), busy=False)
        )
        if row["state"] in ("submitting", "unknown", "resting", "partial", "open"):
            data["busy"] = True
        rec = row["receipt"]
        if not rec.get("avgPx"):
            continue
        sign = 1 if row["draft"]["side"] == "buy" else -1
        q = D(rec["totalSz"]) * sign
        data["quantity"] += q
        data["cash"] -= q * D(rec["avgPx"])
        if sign < 0 or row["created"] + timedelta(
            days=job["spec"]["hold"]
        ) <= datetime.now(UTC):
            data["due"] += q
    for key, data in balances.items():
        price = indexed[key]["result"].get("price")
        data["net"] = str(data["cash"] + data["quantity"] * D(price)) if price else None
        for field in ("quantity", "cash", "due"):
            data[field] = str(data[field])
    return balances


def check_signal(db, job, address, side, symbol):
    spec = job["spec"]
    r = job["result"]
    if (
        job["kind"] != "strategy"
        or job["state"] != "active"
        or job["error"]
        or symbol != spec["symbol"]
        or not r.get("price")
        or datetime.now(UTC) - job["updated"] > timedelta(minutes=10)
    ):
        raise Conflict("Strategy inactive or stale")
    balance = positions(db, job["owner"], address, [job]).get(job["id"], {})
    if balance.get("busy"):
        raise Conflict("Reconcile prior orders first")
    if side == "sell":
        due = D(balance.get("due", "0"))
        if due <= 0 or due > D(balance["quantity"]):
            raise Conflict("No verified Testnet exit due")
        return "exit:" + datetime.now(UTC).date().isoformat(), due
    if (
        not r.get("canEnter")
        or r.get("last") != (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        or D(str(spec["capital"])) + D(balance.get("cash", "0"))
        < D(str(spec["amount"]))
    ):
        raise Conflict("No funded entry for the most recent close")
    return r["last"], None


def prepare(owner, action, session=None, trigger=None, minutes=2):
    with connect() as db:
        address = bound(db, owner)
        if (
            trigger
            and db.execute(
                "SELECT 1 FROM trade_requests WHERE owner=%s AND trigger_id=%s",
                (owner, trigger),
            ).fetchone()
        ):
            raise Conflict("This trigger already has an order card")
    strategy = action.strategy
    quantity = None
    if strategy:
        with connect() as db:
            job = work.item(db, owner, strategy)
            if (
                action.kind != "order"
                or action.limit
                or action.usd != job["spec"].get("amount")
            ):
                raise Conflict("Use the published order configuration")
            trigger, quantity = check_signal(
                db, job, address, action.side, action.symbol
            )
    if action.kind == "cancel":
        draft = testnet.build_cancel(address, action.oid, action.symbol)
    else:
        draft = testnet.build_order(
            action.symbol,
            action.side,
            action.usd,
            action.limit,
            quantity,
            action.reduce,
        )
    with connect() as db:
        key = uuid4()
        if strategy:
            # Expired reviews and refused requests sent nothing, so the same
            # signal may be reviewed again. Anything submitted keeps its trigger.
            db.execute(
                """UPDATE trade_requests SET trigger_id=NULL,
                state=CASE WHEN state='review' THEN 'expired' ELSE state END
                WHERE strategy_id=%s AND owner=%s AND trigger_id=%s AND
                (state='rejected' OR (state='review' AND expires<=now()))""",
                (strategy, owner, trigger),
            )
        row = db.execute(
            """INSERT INTO trade_requests(id,owner,address,draft,
            session_id,strategy_id,trigger_id,expires)
            VALUES (%s,%s,%s,%s,%s,%s,%s,now()+make_interval(mins => %s))
            ON CONFLICT DO NOTHING RETURNING *""",
            (key, owner, address, Jsonb(draft), session, strategy, trigger, minutes),
        ).fetchone()
        if not row:
            raise Conflict("Strategy signal already reviewed")
        work.event(db, owner, key, "trade", "Testnet · review", draft)
    return public(row)


def triggered(job, result, title, detail):
    """A fired alert with an order attached prepares one card; a person confirms it."""
    spec = job["spec"]
    action = Action(
        kind="order",
        symbol=spec["symbol"],
        side=spec["side"],
        usd=spec["usd"],
        reduce=spec.get("reduce"),
    )
    moment = result.get("day") or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M")
    try:
        card = prepare(
            job["owner"], action, job["session_id"], f"alert:{job['id']}:{moment}", 15
        )
    except Problem as exc:
        return f"{title} · order not prepared: {exc.detail}", detail
    return f"{title} · order card ready", detail | {"trade": str(card["id"])}


def public(row):
    return dict(
        id=row["id"],
        kind="trade",
        state=row["state"],
        spec=row["draft"],
        result=row["receipt"],
        address=row["address"],
        expires=row["expires"],
        strategy=row["strategy_id"],
    )


def process(owner, key, confirm):
    with connect() as db:
        row = work.require(
            db.execute(
                """SELECT *,expires<=now() AS expired FROM trade_requests
            WHERE owner=%s AND id=%s FOR UPDATE""",
                (owner, key),
            ).fetchone()
        )
        if bound(db, owner) != row["address"]:
            raise Conflict("Account changed")
        if confirm:
            if row["state"] != "review":
                return public(row)
            if row["expired"]:
                raise Conflict("Review expired. Request a new order.")
            if row["strategy_id"]:
                job = work.item(db, owner, row["strategy_id"], True)
                d = row["draft"]
                trigger, qty = check_signal(
                    db, job, row["address"], d["side"], d["symbol"]
                )
                if trigger != row["trigger_id"] or (qty and qty != D(d["quantity"])):
                    raise Conflict("Strategy signal no longer active")
            if not testnet.credentials(owner, row["address"]):
                raise Forbidden("Signing disabled")
            db.execute(
                "UPDATE trade_requests SET "
                "state='submitting',updated=now() WHERE id=%s",
                (key,),
            )
            work.event(db, owner, key, "trade", "Testnet · confirmed")
        elif row["state"] in ("review", "rejected", "expired"):
            return public(row)
    try:
        status, receipt = testnet.submit(row) if confirm else testnet.reconcile(row)
    except testnet.Refused as exc:
        status, receipt = "rejected", {"reason": str(exc)}
    except Exception:
        status, receipt = "unknown", row["receipt"]
    with connect() as db:
        current = db.execute(
            "SELECT * FROM trade_requests WHERE id=%s AND owner=%s FOR UPDATE",
            (key, owner),
        ).fetchone()
        if (
            current["state"] != ("submitting" if confirm else row["state"])
            or current["receipt"] != row["receipt"]
            or (current["state"] == status and current["receipt"] == receipt)
        ):
            return public(current)
        # Rows saved before reconcile normalised the spelling may still say canceled.
        if status == "unknown" and current["state"] in (
            "filled",
            "cancelled",
            "canceled",
        ):
            return public(current)
        fresh = db.execute(
            "UPDATE trade_requests SET "
            "state=%s,receipt=%s,updated=now() WHERE id=%s RETURNING *",
            (status, Jsonb(receipt), key),
        ).fetchone()
        work.event(db, owner, key, "trade", "Testnet · " + status, receipt)
        return public(fresh)


def due_reconciliation():
    with connect() as db:
        row = db.execute("""UPDATE trade_requests SET updated=now() WHERE id=(
            SELECT id FROM trade_requests
            WHERE (state IN ('submitting','unknown','resting','partial','open')
                 OR (state='filled' AND NOT receipt ? 'fills'))
            AND EXISTS (SELECT 1 FROM testnet_accounts a WHERE
                 a.owner=trade_requests.owner AND a.address=trade_requests.address)
            AND updated<now()-interval '30 seconds' AND created>now()-interval '1 day'
            ORDER BY updated LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING id,owner""").fetchone()
    if row:
        process(row["owner"], row["id"], False)
