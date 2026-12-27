"""AI Workspace chat and historical experiment runs. Both need a database account."""

import asyncio
import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from . import accounts, agent, database, work
from .accounts import Owner
from .context import assemble
from .contracts import Chat

router = APIRouter()
log = logging.getLogger(__name__)
REVIEW = "Review before confirming · 请核对后确认"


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
    context, refs, history = await asyncio.to_thread(assemble, uid, query)
    try:
        async with agent.turn(uid):
            done = await agent.ask(
                query.question, history, context, owner=uid, session=query.session_id
            )
    except agent.Busy as exc:
        raise HTTPException(429, str(exc)) from None
    except Exception as exc:
        if getattr(exc, "status_code", None) == 429:
            raise HTTPException(429, "GLM quota or rate limit") from None
        # Diagnosable without logging the question, context or credentials.
        log.warning("Chat failed: %s: %s", type(exc).__name__, str(exc)[:300])
        raise HTTPException(502, "GLM response unavailable or invalid") from None
    # The model writes the answer; cards carry the authoritative state of each write.
    answer = done.answer + ("\n\n" + REVIEW if done.actions or done.plan else "")
    return {
        "answer": answer,
        "actions": done.actions,
        "sources": list(dict.fromkeys(r["source"] for r in done.reads)),
        "recall": refs,
        "earlier": len(context.get("earlier", [])),
        "suggestion": done.suggestion,
        "plan": done.plan,
        "id": done.plan_id,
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
