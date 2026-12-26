from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from .research import router

app = FastAPI(title="PingAI", version="0.1.0")


class Status(BaseModel):
    status: Literal["ok"]
    network: Literal["testnet"]
    trading_enabled: Literal[False]


@app.get("/api/v1/status")
def status() -> Status:
    """Report the API process state only. No exchange or wallet is contacted."""
    return Status(status="ok", network="testnet", trading_enabled=False)


app.include_router(router)
