import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import accounts
from app.api import operations, research
from app.errors import Problem
from app.knowledge import embeddings, memory
from app.market import quotes


@asynccontextmanager
async def lifespan(app):
    # In the background, so startup and status checks never wait for it.
    threading.Thread(target=embeddings.warm, daemon=True).start()
    yield


app = FastAPI(title="PingAI", version="0.1.0", lifespan=lifespan)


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
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1", "testclient"}
        or request.headers.get("origin")
        or request.headers.get("x-pingai") != "workspace"
    ):
        raise HTTPException(403, "Local workspace only")


# Every workspace route resolves its account on the server and accepts local calls only.
workspace = APIRouter(prefix="/api/v1", dependencies=[Depends(local)])
for module in (accounts, memory, operations, quotes, research):
    workspace.include_router(module.router)
app.include_router(workspace)
