import asyncio
import re
import threading
from contextlib import asynccontextmanager
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import accounts, public_access
from app.api import account_controls, operations, research, strategy_advice
from app.errors import Forbidden, Problem
from app.knowledge import embeddings, memory
from app.market import discover, quotes


@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(public_access.ready)
    # In the background, so startup and status checks never wait for it.
    threading.Thread(target=embeddings.warm, daemon=True).start()
    yield


app = FastAPI(
    title="PingAI",
    version="0.1.0",
    lifespan=lifespan,
    openapi_url=None if public_access.enabled() else "/openapi.json",
)


class Status(BaseModel):
    status: Literal["ok"]
    network: Literal["testnet"]
    trading_enabled: Literal[False]


@app.get("/api/v1/status")
def status() -> Status:
    """Report the API process state only. No exchange or wallet is contacted."""
    return Status(status="ok", network="testnet", trading_enabled=False)


@app.exception_handler(Problem)
def problem(request: Request, exc: Problem):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status)


def local(request: Request):
    if public_access.enabled():
        return
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1", "testclient"}
        or request.headers.get("origin")
        or request.headers.get("x-pingai") != "workspace"
    ):
        raise HTTPException(403, "Local workspace only")


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    # Never echo submitted passwords, signatures or raw bodies.
    if public_access.enabled():
        return JSONResponse({"detail": "Invalid request"}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(psycopg.Error)
def unavailable(request: Request, exc: psycopg.Error):
    return JSONResponse({"detail": "Workspace unavailable"}, status_code=503)


def group(path, method):
    if path in {"identity", "register", "login"}:
        return "identity"
    if path in {
        "wallet/agent/prepare",
        "wallet/agent/confirm",
        "account/prepare",
        "account/confirm",
    }:
        return "authorize"
    if path in {"chat", "chat/approve", "strategy/advice"}:
        return "turn"
    if path == "chat/stop":
        return "stop"
    if path.startswith("market/"):
        return "market"
    if method != "GET" or path in {"account", "wallet/agent"}:
        return "action"
    return "workspace"


# Anonymous research on Railway. A new route stays closed until it is listed here.
# chat/approve only ever decides trades, conditional orders and publication.
RESEARCH = re.compile(
    r"/api/v1/(?:identity|logout|sessions|memories(?:/[^/]+)?|operations|read|"
    r"market/(?:chart|search|symbols|news)|model|chat(?:/stop)?|runs/[^/]+|"
    r"prepare|command|alert-replay)"
)


async def authorize(request):
    def one(name):
        values = request.headers.getlist(name)
        return values[0] if len(values) == 1 else ""

    if one("x-pingai") != "workspace":
        raise Forbidden("Invalid workspace proxy")
    network = public_access.authenticate(
        one("origin"), one("x-pingai-service"), one("x-pingai-client-ip")
    )
    path = request.url.path.removeprefix("/api/v1/")
    limit = {"sessions": 16 * 1024 * 1024, "chat": 256 * 1024}.get(path, 64 * 1024)
    size = one("content-length") if "content-length" in request.headers else "0"
    if (
        "transfer-encoding" in request.headers
        or not size.isascii()
        or not size.isdigit()
        or len(size) > 10
        or int(size) > limit
    ):
        raise HTTPException(413, "Request too large")
    request.state.access_group = group(path, request.method)
    await asyncio.to_thread(public_access.rate, request.state.access_group, network)
    if path in {"register", "login"}:
        await asyncio.to_thread(public_access.rate, "password", network)
    if not RESEARCH.fullmatch(request.url.path):
        public_access.require_accounts()
    return network


class PublicGuard:
    """Authenticate even malformed bodies before parsing, without buffering streams."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or not public_access.enabled()
            or (scope["path"] == "/api/v1/status" and scope["method"] == "GET")
        ):
            return await self.app(scope, receive, send)
        try:
            network = await authorize(Request(scope))
        except (Problem, HTTPException) as exc:
            code = exc.status if isinstance(exc, Problem) else exc.status_code
            return await JSONResponse({"detail": exc.detail}, status_code=code)(
                scope, receive, send
            )
        token = public_access.source.set(network)
        try:
            await self.app(scope, receive, send)
        finally:
            public_access.source.reset(token)


app.add_middleware(PublicGuard)
workspace = APIRouter(prefix="/api/v1", dependencies=[Depends(local)])
for module in (
    accounts,
    memory,
    operations,
    quotes,
    discover,
    research,
    account_controls,
    strategy_advice,
):
    workspace.include_router(module.router)
app.include_router(workspace)
