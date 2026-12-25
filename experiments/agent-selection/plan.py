"""Isolate model output validation from domain validation and approval."""

import asyncio
import os

os.environ["PYDANTIC_AI_NO_VERSION_CHECK"] = "1"
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal["set_signal_max_age"]
    target: str
    expected_revision: int
    hours: int = Field(gt=0, le=24)
    basis: Literal["available_at"]


initial = dict(
    op="set_signal_max_age",
    target="ETH",
    expected_revision=4,
    hours=12,
    basis="available_at",
)


async def check(patch):
    def respond(messages, info):
        return ModelResponse(
            parts=[ToolCallPart(info.output_tools[0].name, initial | patch)]
        )

    planner = Agent(FunctionModel(respond), output_type=Proposal, retries=0)
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    try:
        proposal = (
            await planner.run("Change only ETH to twelve hours after classification.")
        ).output
    except UnexpectedModelBehavior:
        return "invalid_output"
    if proposal.target != "ETH":
        return "scope_conflict"
    if proposal.expected_revision != 4:
        return "stale"
    return "preview_only"


async def main():
    for patch, expected in [
        ({}, "preview_only"),
        ({"target": "BTC"}, "scope_conflict"),
        ({"expected_revision": 3}, "stale"),
        ({"hours": 0}, "invalid_output"),
        ({"approved": True}, "invalid_output"),
        ({"basis": "published_at"}, "invalid_output"),
    ]:
        outcome = await check(patch)
        print(patch, outcome)
        assert outcome == expected


if __name__ == "__main__":
    asyncio.run(main())
