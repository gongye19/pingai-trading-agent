"""Owner-scoped approval and cancellation of bounded, non-atomic Testnet plans."""

from fastapi import APIRouter

from app.accounts import Owner
from app.execution import advanced_queue as queue
from app.execution.advanced import Decision, Plan, Preview

router = APIRouter(prefix="/advanced")


@router.post("/preview", response_model_exclude_unset=True)
def preview(body: Preview, owner: Owner) -> Plan:
    return queue.preview(owner, body)


@router.get("/list", response_model_exclude_unset=True)
def plans(owner: Owner) -> dict[str, list[Plan]]:
    return queue.plans(owner)


@router.post("/confirm", response_model_exclude_unset=True)
def confirm(body: Decision, owner: Owner) -> Plan:
    return queue.decide(owner, body)


@router.post("/cancel", response_model_exclude_unset=True)
def cancel(body: Decision, owner: Owner) -> Plan:
    return queue.decide(owner, body, cancel=True)
