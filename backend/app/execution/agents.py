"""Self-service Testnet API Wallet registration, separate from trade approvals."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from eth_account import Account

from app.contracts import Strict
from app.database import connect
from app.errors import Conflict, NotFound, Unavailable
from app.execution import agent_approval as approval
from app.execution import agent_keys as keys


class Prepared(Strict):
    id: UUID
    agentAddress: str
    typedData: dict
    expiresAt: datetime


class Status(Strict):
    id: UUID | None
    available: bool
    manual: bool
    state: Literal["disabled", "pending", "unknown", "active", "revoked"]
    address: str | None
    agentAddress: str | None
    agentName: str | None
    expiresAt: datetime | None


def binding(db, owner):
    """Serialize all transitions with replacement or deletion of the binding."""
    result = db.execute(
        "SELECT address FROM testnet_accounts WHERE owner=%s FOR UPDATE", (owner,)
    ).fetchone()
    if not result:
        return None, None
    address = result["address"]
    row = db.execute(
        "SELECT * FROM testnet_agents WHERE owner=%s AND address=%s",
        (owner, address),
    ).fetchone()
    return address, row


def available(owner, address):
    if keys.manual(owner, address):
        raise Conflict("Manual Testnet signing already configured")
    master = keys.key()
    if not master:
        raise Unavailable("Self-service Testnet signing is not configured")
    return master


def prepare(owner, address):
    with connect() as db:
        bound, old = binding(db, owner)
        if bound != address.lower():
            raise Conflict("Connect this Testnet address first")
        master = available(owner, bound)
        now = datetime.now(UTC)
        if old and (
            old["state"] in ("unknown", "active")
            or (old["state"] == "pending" and old["expires"] > now)
        ):
            raise Conflict("Check or disable the existing API Wallet first")
        wallet = Account.create()
        row = dict(
            owner=owner,
            address=bound,
            id=uuid4(),
            agent=wallet.address.lower(),
            nonce=int(now.timestamp() * 1000),
            expires=now + timedelta(minutes=5),
        )
        db.execute("DELETE FROM testnet_agents WHERE owner=%s", (owner,))
        db.execute(
            """INSERT INTO testnet_agents(owner,address,id,agent,nonce,expires,
                sealed,state) VALUES(%(owner)s,%(address)s,%(id)s,%(agent)s,
                %(nonce)s,%(expires)s,%(sealed)s,'pending')""",
            row | {"sealed": keys.seal(master, row, wallet.key)},
        )
    return Prepared(
        id=row["id"],
        agentAddress=row["agent"],
        typedData=approval.typed_data(row),
        expiresAt=row["expires"],
    )


def status(owner, address, row):
    manual = bool(keys.manual(owner, address))
    master = keys.key()
    configured = bool(master) and not manual
    state = row["state"] if row else "disabled"
    if state == "active" and (not configured or not keys.unseal(master, row)):
        state = "unknown"
        configured = False
    return Status(
        id=row and row["id"],
        available=configured,
        manual=manual,
        state=state,
        address=address,
        agentAddress=row and row["agent"],
        agentName=row and approval.name(row["id"]),
        expiresAt=row["expires"] if state == "pending" else row and row["valid_until"],
    )


def forget(db, row, state="disabled"):
    db.execute(
        """UPDATE testnet_agents SET state=%s, sealed=NULL, valid_until=NULL
           WHERE id=%s AND owner=%s""",
        (state, row["id"], row["owner"]),
    )
    row.update(state=state, sealed=None, valid_until=None)


def reconcile(db, row):
    """Unknown submissions can be resolved only by reading the venue."""
    end = approval.authorization(row["address"], row["agent"], approval.name(row["id"]))
    if end:
        db.execute(
            """UPDATE testnet_agents SET state='active',valid_until=%s
               WHERE owner=%s AND id=%s""",
            (end, row["owner"], row["id"]),
        )
        row.update(state="active", valid_until=end)
    elif row["state"] == "active":
        forget(db, row, "revoked")


def inspect(owner):
    with connect() as db:
        address, row = binding(db, owner)
        if row and row["state"] == "pending" and row["expires"] <= datetime.now(UTC):
            forget(db, row)
        if row and row["state"] in ("active", "unknown"):
            reconcile(db, row)
        return status(owner, address, row)


def disable(owner, challenge: UUID):
    """Erase the local key. The Testnet grant must be revoked on the official site."""
    with connect() as db:
        address, row = binding(db, owner)
        if not row or row["id"] != challenge:
            raise Conflict("Testnet agent changed. Refresh before disabling.")
        if row["state"] != "disabled":
            forget(db, row)
        return status(owner, address, row)


def confirm(owner, challenge, signature):
    # Commit the single-use claim *before* any side effect on the exchange. Even
    # if the process exits during POST, retrying confirm cannot send it again.
    with connect() as db:
        address, row = binding(db, owner)
        if not row or row["id"] != challenge:
            raise NotFound("Unknown Testnet approval")
        if row["state"] != "pending" or row["expires"] <= datetime.now(UTC):
            raise Conflict("Approval expired or already consumed")
        if not keys.unseal(available(owner, address), row):
            raise Unavailable("Testnet signer unavailable")
        verified = approval.verify(row, signature)
        db.execute(
            "UPDATE testnet_agents SET state='unknown' WHERE owner=%s AND id=%s",
            (owner, challenge),
        )
    with connect() as db:
        # Prevent disconnect or disable from racing the one allowed submission.
        address, row = binding(db, owner)
        if (
            not row
            or row["id"] != challenge
            or row["state"] != "unknown"
            or row["expires"] <= datetime.now(UTC)
        ):
            raise Conflict("Approval changed or expired")
        if not keys.unseal(available(owner, address), row):
            raise Unavailable("Testnet signer unavailable")
        result = approval.send(row, verified)
        if result == "err":
            forget(db, row)
        else:
            if result == "ok":
                try:
                    reconcile(db, row)
                except Unavailable:
                    pass  # Keep unknown. Later GETs only read authorization.
            return status(owner, address, row)
    raise Conflict("Hyperliquid Testnet rejected the approval")
