"""Local workspace API. Plans belong to an account or, without a DB, one browser."""

import asyncio
import secrets
import time
from dataclasses import dataclass, field
from threading import Event
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from . import accounts, agent, database, memory, testnet, tools, work
from .context import assemble
from .contracts import Chat, Plan
from .market_data import MissingData, history
from .replay import replay
from .sandbox import InvalidSignal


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


@dataclass
class Experiment:
    owner: str
    plan: Plan
    expires: float = field(default_factory=lambda: time.monotonic() + 3600)
    status: str = "Draft"
    message: str = ""
    report: dict | None = None
    stop: Event = field(default_factory=Event)
    task: asyncio.Task | None = None


runs: dict[UUID, Experiment] = {}
slots = asyncio.Semaphore(2)
model_slot = asyncio.Semaphore(1)


def cleanup():
    for key, r in list(runs.items()):
        if r.expires < time.monotonic() and r.status != "Running":
            del runs[key]


def owned(key: UUID, request: Request):
    cleanup()
    run = runs.get(key)
    uid = (
        str(accounts.user(request))
        if database.url()
        else request.cookies.get("pingai_research")
    )
    if not run or run.owner != uid:
        raise HTTPException(404, "Expired or unavailable experiment")
    return run


@router.get("/model")
def model():
    name, key, _ = agent.config()
    return {"model": name if key else None}


@router.post("/chat")
async def chat(query: Chat, request: Request, response: Response):
    if not agent.config()[1]:
        raise HTTPException(503, "GLM is not configured")
    if model_slot.locked():
        raise HTTPException(429, "GLM is busy")
    uid = None
    refs = []
    context = None
    if database.url():
        uid = await asyncio.to_thread(accounts.user, request)
        context, refs = await asyncio.to_thread(assemble, uid, query)
    try:
        async with model_slot:
            reply = await agent.ask(query, context) if uid else await agent.ask(query)
    except Exception as exc:
        if getattr(exc, "status_code", None) == 429:
            raise HTTPException(429, "GLM quota or rate limit") from None
        raise HTTPException(502, "GLM response unavailable or invalid") from None
    key = None
    action = None
    if reply.action:
        if not uid:
            raise HTTPException(503, "Account storage required for tools")
        try:
            action = await asyncio.to_thread(
                tools.dispatch, uid, reply.action, query.session_id
            )
            reply.answer = (
                action.get("text") or "Review before confirming · 请核对后确认"
            )
        except (HTTPException, testnet.Refused) as exc:
            reply.answer = (
                str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
            )
        except Exception:
            reply.answer = (
                "Data unavailable. No action taken. · 数据不可用，操作未执行。"
            )
    if reply.plan and uid:
        row = await asyncio.to_thread(
            work.add, uid, "experiment", reply.plan.model_dump(), query.session_id
        )
        key = row["id"]
    elif reply.plan:
        cleanup()
        if len(runs) >= 96:
            raise HTTPException(503, "Experiment capacity reached")
        owner = request.cookies.get("pingai_research") or secrets.token_urlsafe(32)
        response.set_cookie(
            "pingai_research", owner, httponly=True, samesite="strict", path="/api"
        )
        key = uuid4()
        runs[key] = Experiment(owner, reply.plan)
    return {
        "answer": reply.answer,
        "action": action,
        "recall": refs,
        "earlier": len((context or {}).get("earlier", [])),
        "suggestion": reply.suggestion if uid else None,
        "plan": reply.plan,
        "id": key,
        "model": agent.config()[0],
    }


async def execute(run: Experiment):
    try:
        async with slots:
            bars = await asyncio.to_thread(history, run.plan.symbol)
            report = await asyncio.to_thread(replay, run.plan, bars, run.stop)
            if not run.stop.is_set():
                run.report = report
                run.status = "Completed"
    except MissingData:
        run.status = "Needs data"
        run.message = "Historical data unavailable or incomplete"
    except InvalidSignal:
        run.status = "Failed"
        run.message = "Python signal failed validation"
    except Exception:
        run.status = "Failed"
        run.message = "Experiment failed or exceeded its limits"
    finally:
        if run.stop.is_set():
            run.status = "Cancelled"
            run.report = None


@router.post("/runs/{key}")
async def start(key: UUID, request: Request):
    if database.url():
        uid = await asyncio.to_thread(accounts.user, request)
        return await asyncio.to_thread(work.experiment, uid, key, "start")
    run = owned(key, request)
    if run.status == "Draft":
        run.status = "Running"
        run.task = asyncio.create_task(execute(run))
    return {"status": run.status}


@router.get("/runs/{key}")
async def result(key: UUID, request: Request):
    if database.url():
        uid = await asyncio.to_thread(accounts.user, request)
        return await asyncio.to_thread(work.experiment, uid, key, None)
    run = owned(key, request)
    return {"status": run.status, "message": run.message, **(run.report or {})}


@router.delete("/runs/{key}")
async def cancel(key: UUID, request: Request):
    if database.url():
        uid = await asyncio.to_thread(accounts.user, request)
        return await asyncio.to_thread(work.experiment, uid, key, "cancel")
    run = owned(key, request)
    if run.status in {"Running", "Draft"}:
        run.stop.set()
        run.status = "Cancelled"
        if run.task:
            run.task.cancel()
    return {"status": run.status}
