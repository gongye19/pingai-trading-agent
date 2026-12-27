"""Durable single-use Testnet wallet reviews. Never store a signature."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.database import connect
from app.errors import Conflict, NotFound
from app.execution import account_actions as actions


def binding(db, owner, address=None):
    row = db.execute(
        "SELECT address,binding_id FROM testnet_accounts WHERE owner=%s FOR UPDATE",
        (owner,),
    ).fetchone()
    if not row or (address and row["address"] != address.lower()):
        raise Conflict("Check your connected Testnet account")
    return row


def recent(owner):
    with connect() as db:
        address = binding(db, owner)["address"]
        latest = db.execute(
            """SELECT id,nonce,state,intent FROM testnet_controls
            WHERE owner=%s AND address=%s AND state NOT IN ('review','replaced')
            ORDER BY nonce DESC LIMIT 1""",
            (owner, address),
        ).fetchone()
    return {"address": address, "latest": latest}


def inspect(owner, address, section, vault):
    with connect() as db:
        before = binding(db, owner, address)
    data = actions.overview(address.lower(), section, vault.lower() if vault else None)
    with connect() as db:
        if binding(db, owner, address) != before:
            raise Conflict("Account changed")
    return dict(owner=before["address"], data=data)


def prepare(owner, request):
    address = request.address.lower()
    with connect() as db:
        before = binding(db, owner, address)
    actions.eligible(address, request.intent)
    with connect() as db:
        if binding(db, owner, address) != before:
            raise Conflict("Account changed")
        if db.execute(
            """SELECT 1 FROM testnet_controls WHERE owner=%s AND address=%s
                        AND state IN ('submitting','unknown')""",
            (owner, address),
        ).fetchone():
            raise Conflict("Check the unresolved Testnet submission. Do not resubmit.")
        db.execute(
            """UPDATE testnet_controls SET state='replaced'
                    WHERE owner=%s AND state='review'""",
            (owner,),
        )
        now = datetime.now(UTC)
        # Avoid reusing a nonce when the same account has multiple workspaces.
        db.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))", ("controls:" + address,)
        )
        last = db.execute(
            "SELECT max(nonce) AS nonce FROM testnet_controls WHERE address=%s",
            (address,),
        ).fetchone()["nonce"]
        nonce = max(int(now.timestamp() * 1000), (last or 0) + 1)
        key = uuid4()
        expires = now + timedelta(minutes=2)
        db.execute(
            """INSERT INTO testnet_controls
            (id,owner,address,binding_id,intent,nonce,state,expires)
            VALUES (%s,%s,%s,%s,%s,%s,'review',%s)""",
            (
                key,
                owner,
                address,
                before["binding_id"],
                Jsonb(request.intent.model_dump()),
                nonce,
                expires,
            ),
        )
    # The browser reconstructs the message independently from the reviewed fields.
    return dict(
        id=key, address=address, nonce=nonce, expiresAt=expires, intent=request.intent
    )


def confirm(owner, key, signature):
    with connect() as db:
        row = db.execute(
            "SELECT * FROM testnet_controls WHERE id=%s AND owner=%s", (key, owner)
        ).fetchone()
        if not row:
            raise NotFound("Unknown Testnet request")
        if row["state"] != "review" or row["expires"] <= datetime.now(UTC):
            raise Conflict("Review expired or already decided")
        address = row["address"]
        if binding(db, owner, address)["binding_id"] != row["binding_id"]:
            raise Conflict("Account changed")
    intent = actions.parse.validate_python(row["intent"])
    body = actions.action(address, intent, row["nonce"])
    sig = actions.verify(address, body, signature)
    actions.eligible(address, intent)
    # Commit the claim first. A crash or timeout must never cause a second POST.
    with connect() as db:
        current = binding(db, owner, address)
        if not db.execute(
            """UPDATE testnet_controls SET state='submitting' WHERE
            id=%s AND owner=%s AND binding_id=%s AND state='review'
            AND expires>clock_timestamp() RETURNING id""",
            (key, owner, current["binding_id"]),
        ).fetchone():
            raise Conflict("Review changed or already decided")
    with connect() as db:
        # Serialize the final dispatch with unlink/rebind, including A -> B -> A.
        current = db.execute(
            "SELECT binding_id FROM testnet_accounts WHERE owner=%s FOR UPDATE",
            (owner,),
        ).fetchone()
        state = "rejected"
        if (
            current
            and current["binding_id"] == row["binding_id"]
            and row["expires"] > datetime.now(UTC)
        ):
            state = actions.submit(body, sig)
        db.execute(
            "UPDATE testnet_controls SET state=%s WHERE id=%s AND owner=%s",
            (state, key, owner),
        )
    return dict(id=key, address=address, state=state)
