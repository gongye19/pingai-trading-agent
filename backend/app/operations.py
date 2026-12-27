"""HTTP routes for durable work, Testnet requests and account activity."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, ValidationError

from . import alert_replay, orders, tools, work
from .accounts import Owner
from .contracts import Action, Strict
from .errors import Invalid, Problem, Unavailable

router = APIRouter()


@router.get("/operations")
def operations(owner: Owner):
    return tools.overview(owner)


class Wallet(Strict):
    address: str | None = Field(default=None, pattern=r"^0x[0-9a-fA-F]{40}$")


@router.post("/wallet")
def bind(body: Wallet, owner: Owner):
    orders.bind(owner, body.address)
    return {"ok": True}


@router.get("/account")
def account(owner: Owner):
    return tools.account(owner)


@router.post("/prepare")
def prepare(body: Action, owner: Owner):
    try:
        return tools.dispatch(owner, body)
    except Problem:
        raise
    except ValidationError:
        raise Invalid("Invalid parameters") from None
    except Exception:
        raise Unavailable("Data unavailable. No action taken.") from None


class AlertReplayRequest(Strict):
    id: UUID


@router.post("/alert-replay")
def replay_alert(body: AlertReplayRequest, owner: Owner) -> alert_replay.Replay:
    """Replay this account's saved UTC condition without starting the alert."""
    return alert_replay.replay(work.controllable(owner, body.id))


class Command(Strict):
    id: UUID
    revision: int = Field(ge=1)
    action: Literal["start", "pause", "resume", "run", "cancel"]


@router.post("/command")
def command(body: Command, owner: Owner):
    row = work.controllable(owner, body.id)
    if row["kind"] == "strategy" and body.action in ("start", "resume"):
        orders.reviewed_account(row["spec"], orders.address(owner))
    return work.public(work.change(owner, body.id, body.action, body.revision))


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
    work.mark_read(owner, body.id)
    return {"ok": True}
