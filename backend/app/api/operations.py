"""HTTP routes for durable work, Testnet requests and account activity."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, SecretStr, ValidationError

from app.accounts import Owner
from app.api import advanced
from app.automation import alert_replay, work
from app.contracts import Action, Strict
from app.conversation import approvals, tools
from app.errors import Invalid, Problem, Unavailable
from app.execution import agents, orders, performance

router = APIRouter()
router.include_router(advanced.router)


@router.get("/operations")
def operations(owner: Owner):
    data = tools.overview(owner)
    tracked = [
        x for x in data["items"] if x["kind"] == "alert" and x["spec"].get("side")
    ]
    placed = orders.executions(owner, [x["id"] for x in tracked])
    for item in tracked:
        item["execution"] = placed.get(str(item["id"]))
    return data


class StrategyQuery(Strict):
    id: UUID


@router.post("/strategy/performance")
def strategy_performance(body: StrategyQuery, owner: Owner) -> performance.Ledger:
    """Only linked orders and fills for one active Testnet strategy."""
    return performance.read(owner, body.id)


class Wallet(Strict):
    address: str | None = Field(default=None, pattern=r"^0x[0-9a-fA-F]{40}$")


@router.post("/wallet")
def bind(body: Wallet, owner: Owner):
    orders.bind(owner, body.address)
    return {"ok": True}


class AgentAddress(Strict):
    address: str = Field(pattern=r"^0x[0-9a-fA-F]{40}$")


class AgentRef(Strict):
    id: UUID


class SignedAgent(AgentRef):
    signature: SecretStr


@router.get("/wallet/agent")
def agent_status(owner: Owner) -> agents.Status:
    return agents.inspect(owner)


@router.post("/wallet/agent/prepare")
def prepare_agent(body: AgentAddress, owner: Owner) -> agents.Prepared:
    return agents.prepare(owner, body.address)


@router.post("/wallet/agent/confirm")
def confirm_agent(body: SignedAgent, owner: Owner) -> agents.Status:
    return agents.confirm(owner, body.id, body.signature.get_secret_value())


@router.post("/wallet/agent/disable")
def disable_agent(body: AgentRef, owner: Owner) -> agents.Status:
    return agents.disable(owner, body.id)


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
    action: Literal["start", "pause", "resume", "run", "cancel", "delete"]


@router.post("/command")
def command(body: Command, owner: Owner):
    row = work.controllable(owner, body.id)
    if body.action in ("start", "resume", "run"):
        if row["kind"] == "alert" and row["spec"].get("side"):
            approvals.check_legacy(owner, body.id)
        orders.check_activation(owner, row)
    return work.public(work.change(owner, body.id, body.action, body.revision))


class Approval(Strict):
    id: UUID
    operation: Literal["confirm", "reconcile"]


@router.post("/trade")
def trade(body: Approval, owner: Owner):
    if body.operation == "confirm":
        approvals.check_legacy(owner, body.id)
    return orders.process(owner, body.id, body.operation == "confirm")


class Read(Strict):
    id: int | None = None


@router.post("/read")
def read(body: Read, owner: Owner):
    work.mark_read(owner, body.id)
    return {"ok": True}
