"""Idea checks: a background agent tests one idea against history with read tools and
the sandbox, then stores its finding. No cards, orders or writes of any kind.

Besides the requested window, the same method runs again on the last 30 days so the
user can compare. That pass starts fresh, reads only 30-day data and no paid sources,
and either stores a complete finding in result.recent or says why in recentError."""

import asyncio
import json
import time
from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_ai import Agent
from pydantic_ai.usage import UsageLimits

from app.contracts import Idea, Strict
from app.conversation import reads

PROMPT = """
You check one investment idea against historical data, in the background. Write in the
language of the hypothesis. Fetch what you need yourself, in parallel where you can:
price_history for daily closes over exactly the requested window (pass its seriesName
to analyze), candles or funding for Hyperliquid coins, news when events matter. Compute
every figure with analyze; never do arithmetic in your head or estimate a number. Use a
sensible benchmark when the idea is relative (a sector ETF against an index, a coin
against BTC). If data is missing or flawed, say what you did about it.
Report: a verdict (supported, refuted, mixed or inconclusive); a summary whose first
sentence is short and natural, answers the hypothesis directly and carries the key
number, or says the sample is too small to tell (the chat shows only that sentence, so
never leave the conclusion for later; at most two more short sentences); three to six
labelled figures; the exact period covered; and caveats such as a short window, gaps
or survivorship.
This is research on past data only: it is not advice and nothing is traded.
"""
RUN_SECONDS = 240
LIMITS = UsageLimits(request_limit=14, tool_calls_limit=50)
# The worker leases an idea for 300 s and drops a result saved later than that.
TOTAL_SECONDS = 280
RECENT_DAYS = 30
RECENT_SECONDS = 100
RECENT_MIN_SECONDS = 45
RECENT_LIMITS = UsageLimits(request_limit=8, tool_calls_limit=25)
RECENT_PASS = (
    "Recent-window pass of a longer check. Apply the same method to the last 30 "
    "completed days only, with price_history(days=30). Paid sources are off. Every "
    "figure must be computed from this window's data."
)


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
        toolsets=[reads.OPEN],
    )


@lru_cache(maxsize=1)
def checker():
    from app.conversation import agent

    name, key, url = agent.config()
    if not key:
        raise RuntimeError("GLM not configured")
    return build(agent.glm(name, key, url), agent.settings(name))


async def check(idea: Idea, owner, session, seconds=RUN_SECONDS, recent=False):
    prompt = idea.model_dump() | {"today": datetime.now(UTC).date().isoformat()}
    if recent:
        # Fresh deps: nothing fetched for the main window can be reused here.
        deps = reads.Deps(
            idea.hypothesis,
            owner,
            session,
            budget=15,
            soft=seconds - 40,
            window=RECENT_DAYS,
            free_only=True,
        )
        prompt |= {"days": RECENT_DAYS, "pass": RECENT_PASS}
        limits = RECENT_LIMITS
    else:
        deps = reads.Deps(idea.hypothesis, owner, session, budget=30, soft=170)
        limits = LIMITS
    async with asyncio.timeout(seconds):
        result = await checker().run(
            json.dumps(prompt, ensure_ascii=False), deps=deps, usage_limits=limits
        )
    return result.output, deps


def report(finding, deps):
    return finding.model_dump() | {
        "sources": list(dict.fromkeys(r["source"] for r in deps.reads if "source" in r))
    }


def recent(idea, owner, session, left):
    """The same method on the last 30 days, within what remains of the lease."""
    seconds = min(RECENT_SECONDS, left)
    if seconds < RECENT_MIN_SECONDS:
        return {"recentError": "No time left in this check for the 30-day window"}
    try:
        finding, deps = asyncio.run(check(idea, owner, session, seconds, recent=True))
    except Exception as exc:  # The main finding stands without this pass.
        return {"recentError": f"30-day check unavailable: {type(exc).__name__}"}
    if not deps.window_computed:
        return {"recentError": "No figures were computed from 30-day data"}
    return {"recent": report(finding, deps)}


def run(job):
    """Worker entry point: returns the stored result, the notification and detail."""
    started = time.monotonic()
    idea = Idea.model_validate(job["spec"])
    finding, deps = asyncio.run(check(idea, job["owner"], job["session_id"]))
    result = report(finding, deps) | {"reads": deps.calls}
    if idea.days == RECENT_DAYS:
        result["recent"] = report(finding, deps)  # The main window is the 30 days.
    else:
        left = TOTAL_SECONDS - (time.monotonic() - started)
        result |= recent(idea, job["owner"], job["session_id"], left)
    title = f"Idea · {idea.title} · {finding.verdict}"
    return result, title, {"verdict": finding.verdict}
