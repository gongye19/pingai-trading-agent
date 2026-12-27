"""Idea checks: a background agent tests one idea against history with read tools and
the sandbox, then stores its finding. No cards, orders or writes of any kind."""

import asyncio
import json
from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_ai import Agent
from pydantic_ai.usage import UsageLimits

from . import reads
from .contracts import Idea, Strict

PROMPT = """
You check one investment idea against historical data, in the background. Write in the
language of the hypothesis. Fetch what you need yourself, in parallel where you can:
price_history for daily closes over exactly the requested window (pass its seriesName
to analyze), candles or funding for Hyperliquid coins, news when events matter. Compute
every figure with analyze; never do arithmetic in your head or estimate a number. Use a
sensible benchmark when the idea is relative (a sector ETF against an index, a coin
against BTC). If data is missing or flawed, say what you did about it.
Report: a verdict (supported, refuted, mixed or inconclusive), a short summary that
answers the user's question directly, three to six labelled figures, the exact period
covered and caveats such as a short window, gaps or survivorship.
This is research on past data only: it is not advice and nothing is traded.
"""
RUN_SECONDS = 240
LIMITS = UsageLimits(request_limit=14, tool_calls_limit=50)


class Figure(Strict):
    label: str = Field(max_length=80)
    value: str = Field(max_length=80)


class Finding(Strict):
    verdict: Literal["supported", "refuted", "mixed", "inconclusive"]
    summary: str = Field(min_length=1, max_length=1500)
    figures: list[Figure] = Field(max_length=8)
    period: str = Field(max_length=80)
    caveats: list[str] = Field(default_factory=list, max_length=4)


def build(model, model_settings=None):
    return Agent(
        model,
        deps_type=reads.Deps,
        output_type=Finding,
        instructions=PROMPT,
        retries=1,
        model_settings=model_settings,
        toolsets=[reads.TOOLS],
    )


@lru_cache(maxsize=1)
def checker():
    from . import agent

    name, key, url = agent.config()
    if not key:
        raise RuntimeError("GLM not configured")
    return build(agent.glm(name, key, url), agent.settings(name))


async def check(idea: Idea, owner, session):
    deps = reads.Deps(idea.hypothesis, owner, session, budget=30, soft=170)
    prompt = json.dumps(
        idea.model_dump() | {"today": datetime.now(UTC).date().isoformat()},
        ensure_ascii=False,
    )
    async with asyncio.timeout(RUN_SECONDS):
        result = await checker().run(prompt, deps=deps, usage_limits=LIMITS)
    return result.output, deps


def run(job):
    """Worker entry point: returns the stored result, the notification and detail."""
    idea = Idea.model_validate(job["spec"])
    finding, deps = asyncio.run(check(idea, job["owner"], job["session_id"]))
    result = finding.model_dump() | {
        "sources": list(
            dict.fromkeys(r["source"] for r in deps.reads if "source" in r)
        ),
        "reads": deps.calls,
    }
    title = f"Idea · {idea.title} · {finding.verdict}"
    return result, title, {"verdict": finding.verdict}
