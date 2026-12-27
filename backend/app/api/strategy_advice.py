"""A separate, tool-free conversation about a completed backtest."""

from fastapi import APIRouter, HTTPException
from openai import APITimeoutError

from app.accounts import Owner
from app.conversation import agent
from app.conversation.strategy_advisor import Advice, Inquiry, advise
from app.errors import Problem

router = APIRouter()


@router.post("/strategy/advice")
async def strategy_advice(body: Inquiry, owner: Owner) -> Advice:
    try:
        return await advise(owner, body)
    except Problem:
        raise
    except agent.Busy as exc:
        raise HTTPException(429, "Strategy advisor is busy") from exc
    except (TimeoutError, APITimeoutError):
        raise HTTPException(504, "Strategy advisor timed out") from None
    except Exception as exc:
        code = 429 if getattr(exc, "status_code", None) == 429 else 502
        raise HTTPException(code, "Strategy advisor unavailable") from None
