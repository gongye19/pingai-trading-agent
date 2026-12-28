"""One short model check, before a card is created, that the user's words ask for it.

The chat model proposes; this check reads only the user's latest message, the two
before it and the proposal, so a translation, a quote, a discussion or a declined
request cannot become a trade, an alert, a task or a release. It never thinks,
writes nothing and fails closed: an error, a timeout or an unclear reply is no."""

import asyncio
import json
import logging

from pydantic_ai import Agent

from app import public_access

log = logging.getLogger(__name__)

EARLIER = 2
SECONDS = 8
CHECK = """You check one proposed action before it is created. Reply with only the
word true or the word false.
true: the user's latest message asks now for this action to be created or sent: a
trade, an alert, a scheduled research task or a strategy going live. A message that
answers the assistant's question about this same request counts.
An alert with a side buys or sells automatically when it triggers. It is true only
when the user asked for that trade. A request only to be notified or reminded is
false for an alert with a side. An alert without a side only notifies: it is false
when the user asked to buy or sell when it triggers.
A company price notification uses its plain stock ticker, e.g. NVDA for Nvidia.
A prefixed contract such as xyz:NVDA is a different market and requires a request
for that derivative. A price alert may use above or below to reach a target when
the user specified no direction.
A symbol, side, amount, price or direction different from what the user asked is
false. Defaults the user left open, such as how long it lasts or how often it
checks, are fine.
false: the message translates or quotes words, asks what something means, discusses
pros, cons or risks, is hypothetical, declines, postpones or withdraws a request, or
asks for something else. When unsure, reply false."""


async def judge(question: str, earlier: tuple[str, ...], proposal: dict) -> bool:
    """Whether the user's words ask for this proposal now. Never raises."""
    from app.conversation import agent as chat  # The chat agent imports this module.

    try:
        name, key, url = chat.config()
        if not key:
            return False
        settings = chat.settings(name)
        settings |= {"max_tokens": 8, "extra_body": {"thinking": {"type": "disabled"}}}
        model = chat.glm(name, key, url)
        if model.always_thinks:
            settings["max_tokens"] = 512  # Includes hidden reasoning.
        model.wrapped.client.max_retries = 0  # One attempt inside the time limit.
        checker = Agent(model, instructions=CHECK, retries=0)
        words = {
            "latest": question,
            "earlier": list(earlier)[-EARLIER:],
            "proposal": proposal,
        }
        async with asyncio.timeout(SECONDS):
            result = await checker.run(
                json.dumps(words, ensure_ascii=False, default=str),
                model_settings=settings,
            )
        # A cut-off, filtered or otherwise unfinished reply is not an answer.
        if result.response.finish_reason != "stop":
            return False
        return result.output.strip().lower() in ("true", "true.")
    except public_access.Limit:
        raise
    except Exception as exc:
        # Diagnosable without logging the question or credentials.
        log.warning("Intent check failed: %s", type(exc).__name__)
        return False
