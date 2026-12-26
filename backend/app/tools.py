"""Allow-listed Agent tools. Mutations return human review cards."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field, ValidationError

from . import orders, signals, strategies, testnet, work
from .accounts import Owner
from .contracts import Action, Strict
from .database import connect

router = APIRouter()


def public(row):
    return {
        k: row[k]
        for k in (
            "id",
            "kind",
            "state",
            "spec",
            "revision",
            "error",
            "due",
            "updated",
            "source_id",
            "session_id",
        )
    } | {"result": row["result"]}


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
        items=[public(x) | {"testnet": balances.get(x["id"])} for x in items],
        trades=[orders.public(x) for x in trades],
        events=events,
        unread=count,
        address=wallet and wallet["address"],
        signing=bool(wallet and testnet.credentials(owner, wallet["address"])),
    )


@router.get("/operations")
def operations(owner: Owner):
    return overview(owner)


class Wallet(Strict):
    address: str | None = Field(default=None, pattern=r"^0x[0-9a-fA-F]{40}$")


@router.post("/wallet")
def bind(body: Wallet, owner: Owner):
    with connect() as db:
        db.execute("DELETE FROM testnet_accounts WHERE owner=%s", (owner,))
        if body.address:
            db.execute(
                "INSERT INTO testnet_accounts(owner,address) VALUES(%s,%s)",
                (owner, body.address.lower()),
            )
        work.event(
            db,
            owner,
            owner,
            "account",
            "Testnet address connected" if body.address else "Testnet disconnected",
        )
    return {"ok": True}


@router.get("/account")
def account(owner: Owner):
    with connect() as db:
        address = orders.bound(db, owner)
    try:
        return testnet.account(address)
    except Exception:
        raise HTTPException(503, "Testnet account unavailable") from None


def dispatch(owner, a, session=None):
    k = a.kind
    if k == "quote":
        price, source = signals.quote(a.symbol)
        return {"kind": k, "text": f"{a.symbol} · {price} USD · {source}"}
    if k == "account":
        data = account(owner)
        return {
            "kind": k,
            "text": "\n".join(
                [
                    f"Testnet · equity {data['equity']} USD · "
                    f"available {data['available']} USD",
                    f"{len(data['positions'])} positions · "
                    f"{len(data['orders'])} orders",
                    *[
                        f"{v['coin']} × {v['szi']} · P&L {v['unrealizedPnl']}"
                        for v in data["positions"][:10]
                    ],
                    *[
                        f"#{v['oid']} {v['coin']} {v['side']} {v['sz']} "
                        f"@ {v['limitPx']}"
                        for v in data["orders"][:10]
                    ],
                    *[
                        f"Fill #{v['oid']} {v['coin']} {v['dir']} {v['sz']} @ {v['px']}"
                        for v in data["fills"][:5]
                    ],
                ]
            ),
        }
    if k == "list":
        items = [x for x in overview(owner)["items"] if x["state"] != "draft"]
        return {
            "kind": k,
            "text": "\n".join(
                f"{x['kind']} · {x['spec'].get('query') or x['spec']['symbol']}"
                f" · {x['state']} · {x['id']}"
                for x in items
            )
            or "No active records",
        }
    if k in {"order", "cancel"}:
        return orders.prepare(owner, a, session)
    if k == "publish":
        target = a.target
        if not target and session:
            with connect() as db:
                row = db.execute(
                    """SELECT id FROM work_items WHERE owner=%s AND session_id=%s
                    AND kind='experiment' AND state='completed'
                    ORDER BY created DESC LIMIT 1""",
                    (owner, session),
                ).fetchone()
                target = row and row["id"]
        if not target:
            raise HTTPException(409, "Choose a completed experiment")
        return public(strategies.prepare(owner, target, a.capital, a.usd, session))
    if k in {"pause", "resume", "run"}:
        with connect() as db:
            item = work.item(db, owner, a.target)
        if item["kind"] == "experiment":
            raise HTTPException(409, "Use experiment controls")
        return public(item) | {"operation": k}
    if a.source == "X" and not signals.x_token(owner):
        raise HTTPException(
            409, "X access is not configured. Select an authorized source."
        )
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
    return public(work.add(owner, k, spec, session))


@router.post("/prepare")
def prepare(body: Action, owner: Owner):
    try:
        return dispatch(owner, body)
    except HTTPException:
        raise
    except testnet.Refused as e:
        raise HTTPException(422, str(e)) from None
    except ValidationError:
        raise HTTPException(422, "Invalid parameters") from None
    except Exception:
        raise HTTPException(503, "Data unavailable. No action taken.") from None


class Command(Strict):
    id: UUID
    revision: int = Field(ge=1)
    action: Literal["start", "pause", "resume", "run"]


@router.post("/command")
def command(body: Command, owner: Owner):
    with connect() as db:
        if work.item(db, owner, body.id)["kind"] == "experiment":
            raise HTTPException(409, "Use experiment controls")
    return public(work.change(owner, body.id, body.action, body.revision))


class Approval(Strict):
    id: UUID
    operation: Literal["confirm", "reconcile"]


@router.post("/trade")
def trade(body: Approval, owner: Owner):
    return orders.process(owner, body.id, body.operation == "confirm")


class Read(Strict):
    id: int | None = None


@router.post("/read")
def read(body: Read, owner: Owner):
    with connect() as db:
        db.execute(
            "UPDATE work_events SET unread=false WHERE owner=%s AND "
            "(%s::bigint IS NULL OR id=%s)",
            (owner, body.id, body.id),
        )
    return {"ok": True}
