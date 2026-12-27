"""NDJSON chat streaming: the answer text as the model writes it, then the full reply.

A chat request with `Accept: application/x-ndjson` gets one JSON object per line:
{"type": "delta", "text": ...} for each piece of answer text and
{"type": "progress", "stage": ..., "status": "start" | "done"} while tools run, then
exactly one of {"type": "done", "reply": <the JSON reply>} or
{"type": "error", "status", "detail"}. Deltas are provisional. Text written before a
tool call, or rejected by the answer check, streams too, so the done reply is
authoritative, approvals included.

Progress names only the kind of work (STAGES), never the tool, its arguments, its
result or the model's reasoning. A stage starts when its first tool call begins and
is done when the last one returns; every started stage is done before the done line.

The turn runs in its own task. A client that disconnects does not cancel it half-way:
tools run once, a paused approval is saved and the account lock is released when the
turn ends, exactly as for a JSON request.
"""

import asyncio
import json
import logging
from collections import Counter
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
)

from .contracts import dangerous
from .errors import Problem

MEDIA = "application/x-ndjson"
DOC = {
    200: {
        "description": f"With Accept: {MEDIA}, delta and progress lines and then "
        "one done or error line",
        "content": {MEDIA: {}},
    }
}
log = logging.getLogger(__name__)
# Turns whose client went away still finish; this keeps their tasks referenced.
running = set()
# Every agent tool belongs to one stage; prepare_action is decided by its action.
STAGES = {
    "market": (
        "quote",
        "price_history",
        "search_symbols",
        "find_market",
        "market_snapshot",
        "candles",
        "funding_history",
        "order_book",
    ),
    "account": (
        "testnet_account",
        "testnet_history",
        "order_status",
        "workspace_records",
    ),
    "experiment": ("experiment_ledger", "propose_strategy", "validate_idea"),
    "research": (
        "analyze",
        "news",
        "crypto_sentiment",
        "defi_overview",
        "treasury_yields",
        "web_search",
        "news_search",
        "x_posts",
        "search_trends",
        "fundamentals",
    ),
    "memory": ("suggest_memory",),
}
STAGE = {tool: stage for stage, names in STAGES.items() for tool in names}


def wanted(request):
    return MEDIA in request.headers.get("accept", "")


def stage(call):
    """The stage of one tool call: actions waiting for a person are review, other
    actions (alerts, tasks, controls) are monitor. Unknown tools have none."""
    if call.tool_name != "prepare_action":
        return STAGE.get(call.tool_name)
    action = call.args_as_dict().get("action")
    action = action if isinstance(action, dict) else {}
    armed = dangerous(SimpleNamespace(kind=action.get("kind"), side=action.get("side")))
    return "review" if armed else "monitor"


def relay(*steps):
    """A Pydantic AI event handler that passes every event to each step in turn."""

    async def handle(ctx, events):
        async for event in events:
            for step in steps:
                step(event)

    return handle


def text_parts(emit):
    """Answer text only, as it arrives. A new text part starts on a new paragraph."""
    wrote = gap = False

    def step(event):
        nonlocal wrote, gap
        if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
            text, gap = event.part.content, wrote
        elif isinstance(event, PartDeltaEvent) and isinstance(
            event.delta, TextPartDelta
        ):
            text = event.delta.content_delta
        else:
            return
        if text:
            emit("\n\n" + text if gap else text)
            wrote, gap = True, False

    return step


def answer_text(emit):
    """A Pydantic AI event handler that passes on answer text only, as it arrives.

    Reasoning, tool names, arguments and results are other event and part types, so
    they never reach `emit`."""
    return relay(text_parts(emit))


class Progress:
    """Tool calls as stage start and done, from the run's own call and result events."""

    def __init__(self, emit):
        self.emit, self.calls, self.open = emit, {}, Counter()

    def __call__(self, event):
        if isinstance(event, FunctionToolCallEvent):
            name = stage(event.part)
            if name and event.tool_call_id not in self.calls:
                self.calls[event.tool_call_id] = name
                self.open[name] += 1
                if self.open[name] == 1:
                    self.emit(name, "start")
        elif isinstance(event, FunctionToolResultEvent):
            name = self.calls.pop(event.tool_call_id, None)
            if name:
                self.open[name] -= 1
                if not self.open[name]:
                    self.emit(name, "done")

    def finish(self):
        """A call paused for approval, or cut off by the time limit, has no result
        event. Its stage is done when the turn is."""
        for name, count in self.open.items():
            if count:
                self.emit(name, "done")
        self.calls.clear()
        self.open.clear()


def error(exc):
    """The same status and detail the JSON route would answer with."""
    if isinstance(exc, HTTPException):
        return {"type": "error", "status": exc.status_code, "detail": exc.detail}
    if isinstance(exc, Problem):
        return {"type": "error", "status": exc.status, "detail": exc.detail}
    # Never the message: it may carry provider or request details.
    log.warning("Chat stream failed: %s", type(exc).__name__)
    return {"type": "error", "status": 500, "detail": "Internal Server Error"}


def ndjson(work):
    """Stream one chat turn. `work(events)` runs it and returns the reply."""
    queue = asyncio.Queue()

    put = queue.put_nowait

    async def turn():
        try:
            progress = Progress(
                lambda s, status: put(
                    {"type": "progress", "stage": s, "status": status}
                )
            )
            text = text_parts(lambda t: put({"type": "delta", "text": t}))
            reply = jsonable_encoder(await work(relay(text, progress)))
            progress.finish()
            put({"type": "done", "reply": reply})
        except Exception as exc:
            put(error(exc))
        finally:
            put(None)

    task = asyncio.create_task(turn())
    running.add(task)
    task.add_done_callback(running.discard)

    async def lines():
        while (item := await queue.get()) is not None:
            yield json.dumps(item, ensure_ascii=False) + "\n"

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(lines(), media_type=MEDIA, headers=headers)
