"""AI Workspace chat and historical experiment runs. Both need a database account."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from . import accounts, agent, database, tools, work
from .accounts import Owner
from .context import assemble
from .contracts import Chat
from .errors import Problem

router = APIRouter()
REVIEW = "Review before confirming · 请核对后确认"
UNAVAILABLE = "Data unavailable. No action taken. · 数据不可用，操作未执行。"


@router.get("/model")
def model():
    # Without accounts the browser keeps its local demo instead of a partial model.
    name, key, _ = agent.config()
    return {"model": name if key and database.url() else None}


def act(owner, action, session):
    """Run one intent. A refusal becomes text; it never stops the other intents."""
    try:
        return tools.dispatch(owner, action, session)
    except Problem as exc:
        return {"kind": action.kind, "text": exc.detail}
    except Exception:
        return {"kind": action.kind, "text": UNAVAILABLE}


@router.post("/chat")
async def chat(query: Chat, request: Request):
    if not agent.config()[1]:
        raise HTTPException(503, "GLM is not configured")
    uid = await asyncio.to_thread(accounts.user, request)
    context, refs, history = await asyncio.to_thread(assemble, uid, query)
    try:
        async with agent.turn(uid):
            reply, reads = await agent.ask(query.question, history, context)
    except agent.Busy as exc:
        raise HTTPException(429, str(exc)) from None
    except Exception as exc:
        if getattr(exc, "status_code", None) == 429:
            raise HTTPException(429, "GLM quota or rate limit") from None
        raise HTTPException(502, "GLM response unavailable or invalid") from None
    actions = [
        await asyncio.to_thread(act, uid, a, query.session_id) for a in reply.actions
    ]
    if actions:
        # Host-written lines replace the model's wording so it cannot claim a write.
        # Prices the model read stay visible through the tool data itself.
        texts = [t for t in map(tools.read_text, reads) if t]
        texts += [a["text"] for a in actions if "text" in a]
        cards = any("text" not in a for a in actions)
        reply.answer = "\n\n".join(texts + [REVIEW] * cards)
    key = None
    if reply.plan:
        row = await asyncio.to_thread(
            work.add, uid, "experiment", reply.plan.model_dump(), query.session_id
        )
        key = row["id"]
    return {
        "answer": reply.answer,
        "actions": actions,
        "sources": list(dict.fromkeys(r["source"] for r in reads)),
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
