"""Local workspace API. Every plan, tool and run belongs to a database account."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from . import accounts, agent, database, memory, testnet, tools, work
from .accounts import Owner
from .context import assemble
from .contracts import Chat


def local(request: Request):
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1", "testclient"}
        or request.headers.get("origin")
        or request.headers.get("x-pingai") != "workspace"
    ):
        raise HTTPException(403, "Local workspace only")


router = APIRouter(prefix="/api/v1/research", dependencies=[Depends(local)])
router.include_router(accounts.router)
router.include_router(memory.router)
router.include_router(tools.router)
model_slot = asyncio.Semaphore(1)
REVIEW = "Review before confirming · 请核对后确认"
UNAVAILABLE = "Data unavailable. No action taken. · 数据不可用，操作未执行。"


@router.get("/model")
def model():
    # Without accounts the browser keeps its local demo instead of a partial model.
    name, key, _ = agent.config()
    return {"model": name if key and database.url() else None}


@router.post("/chat")
async def chat(query: Chat, request: Request):
    if not agent.config()[1]:
        raise HTTPException(503, "GLM is not configured")
    uid = await asyncio.to_thread(accounts.user, request)
    if model_slot.locked():
        raise HTTPException(429, "GLM is busy")
    context, refs = await asyncio.to_thread(assemble, uid, query)
    try:
        async with model_slot:
            reply = await agent.ask(query, context)
    except Exception as exc:
        if getattr(exc, "status_code", None) == 429:
            raise HTTPException(429, "GLM quota or rate limit") from None
        raise HTTPException(502, "GLM response unavailable or invalid") from None
    action = None
    if reply.action:
        try:
            action = await asyncio.to_thread(
                tools.dispatch, uid, reply.action, query.session_id
            )
            reply.answer = action.get("text") or REVIEW
        except HTTPException as exc:
            reply.answer = str(exc.detail)
        except testnet.Refused as exc:
            reply.answer = str(exc)
        except Exception:
            reply.answer = UNAVAILABLE
    key = None
    if reply.plan:
        row = await asyncio.to_thread(
            work.add, uid, "experiment", reply.plan.model_dump(), query.session_id
        )
        key = row["id"]
    return {
        "answer": reply.answer,
        "action": action,
        "recall": refs,
        "earlier": len(context.get("earlier", [])),
        "suggestion": reply.suggestion,
        "plan": reply.plan,
        "id": key,
        "model": agent.config()[0],
    }


@router.post("/runs/{key}")
def start(key: UUID, owner: Owner):
    return work.experiment(owner, key, "start")


@router.get("/runs/{key}")
def result(key: UUID, owner: Owner):
    return work.experiment(owner, key)


@router.delete("/runs/{key}")
def cancel(key: UUID, owner: Owner):
    return work.experiment(owner, key, "cancel")
