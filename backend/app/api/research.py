"""AI Workspace chat and historical experiment runs. Both need a database account."""

import asyncio
import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from app import accounts, database, public_access
from app.accounts import Owner
from app.automation import work
from app.contracts import Chat, Decision, StopChat
from app.conversation import (
    agent,
    approvals,
    chat_turns,
    controls,
    explanations,
    follow_up,
    library,
    streaming,
)
from app.conversation.context import assemble
from app.errors import Problem

router = APIRouter()
log = logging.getLogger(__name__)
REVIEW = "Review the card before saving · 请核对卡片后保存"


@router.get("/model")
def model():
    # Without accounts the browser keeps its local demo instead of a partial model.
    name, key, _ = agent.config()
    return {"model": name if key and database.url() else None}


async def guarded(uid, work, session=None, *, use_model=True):
    """One reply per conversation. Map provider failures to HTTP errors."""
    try:
        async with agent.turn(uid, session, use_model=use_model):
            return await work()
    except agent.Busy as exc:
        raise HTTPException(429, str(exc)) from None
    except Problem:
        raise
    except Exception as exc:
        if getattr(exc, "status_code", None) == 429:
            raise HTTPException(429, "GLM quota or rate limit") from None
        # Diagnosable without logging the question, context or credentials.
        log.warning("Chat failed: %s", type(exc).__name__)
        raise HTTPException(502, "GLM response unavailable or invalid") from None


def reply(done):
    # The model writes the answer; cards and dialogs carry the authoritative state.
    # Only a draft card still waits on the person; ideas and backtests already run.
    review = not done.approval and any(a.get("state") == "draft" for a in done.actions)
    return {
        "answer": done.answer + ("\n\n" + REVIEW if review else ""),
        "actions": done.actions,
        **({"access": done.access} if done.access else {}),
        "approval": done.approval,
        **({"alertForm": done.form} if done.form else {}),
        "sources": agent.source_names(done),
        "suggestion": done.suggestion,
        "memorySaved": done.memory_saved,
        "plan": done.plan,
        "id": done.plan_id,
        "model": agent.config()[0],
    }


@router.post("/chat", responses=streaming.DOC)
async def chat(query: Chat, request: Request):
    """The reply as JSON, or streamed as NDJSON when the client accepts it."""
    if not agent.config()[1]:
        raise HTTPException(503, "GLM is not configured")
    uid = await asyncio.to_thread(accounts.user, request)

    async def respond(events=None):
        # A stopped or rejected turn pays nothing. A denied turn retires nothing.
        await public_access.begin(uid)
        if not library.requested(query.question):
            await chat_turns.write(approvals.supersede, uid, query.session_id)
        context, refs, history = await asyncio.to_thread(assemble, uid, query)
        done = await agent.ask(
            query.question,
            history,
            context,
            owner=uid,
            session=query.session_id,
            events=events,
        )
        return reply(done) | {
            "evidence": explanations.references(context.get("decisionRecords", [])),
            "recall": refs,
            "earlier": len(context.get("earlier", [])),
        }

    async def run(events=None):
        return await chat_turns.answer(
            uid, query, lambda: guarded(uid, lambda: respond(events), query.session_id)
        )

    return (
        streaming.ndjson(
            run,
            # The server writes these answers, so model text is never shown first.
            stream_text=not (
                controls.requested(query.question) or follow_up.shaped(query.question)
            ),
        )
        if streaming.wanted(request)
        else await run()
    )


@router.post("/chat/stop")
async def stop(body: StopChat, owner: accounts.Owner) -> dict[str, bool]:
    """Stop only this ordinary answer. Never cancel approvals or undo saved work."""
    return {"stopped": await chat_turns.stop(owner, body)}


@router.post("/chat/approve", responses=streaming.DOC)
async def approve(body: Decision, request: Request):
    """The person's decision on a paused run; the run continues from where it was."""
    if not agent.config()[1]:
        raise HTTPException(503, "GLM is not configured")
    uid = await asyncio.to_thread(accounts.user, request)

    async def respond(events=None):
        decline_only = not body.approve and public_access.enabled()
        session = await asyncio.to_thread(approvals.session_for, uid, body.run)
        done = await guarded(
            uid,
            lambda: agent.resume(uid, body.run, body.approve, events=events),
            session,
            use_model=not decline_only,
        )
        rows = await asyncio.to_thread(
            explanations.records, uid, done.session, done.reviewed_id
        )
        if decline_only and not any(
            r["state"] in {"cancelled", "rejected"} for r in rows
        ):
            raise HTTPException(409, "Request is no longer pending")
        return reply(done) | {
            "evidence": explanations.references(rows),
            "recall": [],
            "earlier": 0,
        }

    if streaming.wanted(request):
        return streaming.ndjson(respond, approved=body.approve)
    return await respond()


@router.post("/runs/{key}")
def start(key: UUID, owner: Owner):
    return work.experiment(owner, key, "start")


@router.get("/runs/{key}")
def result(key: UUID, owner: Owner):
    return work.experiment(owner, key)


@router.delete("/runs/{key}")
def cancel(key: UUID, owner: Owner):
    return work.experiment(owner, key, "cancel")
