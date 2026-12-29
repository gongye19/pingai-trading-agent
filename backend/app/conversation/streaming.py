"""NDJSON chat streaming: the answer text as the model writes it, then the full reply.

A chat request with `Accept: application/x-ndjson` gets one JSON object per line:
{"type": "delta", "text": ...} for each piece of answer text and
{"type": "progress", "stage": ..., "status": "start" | "done"} while tools run, then
exactly one of {"type": "done", "reply": <the JSON reply>} or
{"type": "error", "status", "detail"}. The done reply is authoritative, approvals
included. Unless the model commits to a read-only answer, text on write-capable turns is
held: the answer the server checked arrives as one delta just before done, so a
refusal, a clarification or a pending approval never shows the model's own words
about what happened. Turns offered no such tool stream text as it arrives.

Stage progress names only the kind of work (STAGES), never the tool, its arguments, its
result or the model's reasoning. A stage starts when its first tool call begins and
is done when the last one returns; every started stage is done before the done line.

Each call also gets its own lines without a stage, which older clients skip:
{"type": "progress", "step": 1, "action": "check_price", "status": "start",
"symbol": "ETH"}, then "done" or "failed" for the same step. `action` is a key from
ACTIONS, never a tool name or argument; `symbol` is present only when a structured
ticker argument passes the ticker filter. Optional detail contains only validated
facts, never search queries or raw tool output. A failed read, a blocked call
and one cut off by the time limit are "failed"; a trade, publish or armed alert
paused for the person's review is "done". A failed line carries one `reason` from
REASONS, never the error text. In a stream that continues an approved run, the
approved call is "send" or "start" instead of "prepare".

The turn runs in its own task. A client that disconnects does not cancel it half-way:
tools run once, a paused approval is saved and the account lock is released when the
turn ends, exactly as for a JSON request.
"""

import asyncio
import json
import logging
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    RetryPromptPart,
    TextPart,
    TextPartDelta,
)

from app.contracts import TRADES, dangerous, notification_only
from app.conversation import progress as details
from app.conversation import tasks
from app.conversation.agent import idea_object, plan_object
from app.errors import Problem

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
    "experiment": (
        "workspace_experiments",
        "experiment_ledger",
        "propose_strategy",
        "validate_idea",
    ),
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
# What a call does, for the person. Keys are product words, never tool names, so a
# client can label them and tools can be renamed. prepare_action is keyed by what
# the action asks for (see `described`).
ACTION = {
    "quote": "check_price",
    "price_history": "read_price_history",
    "search_symbols": "search_tickers",
    "find_market": "find_hyperliquid_market",
    "market_snapshot": "read_market",
    "candles": "read_candles",
    "funding_history": "read_funding",
    "order_book": "read_order_book",
    "testnet_account": "read_testnet_account",
    "testnet_history": "read_testnet_history",
    "order_status": "check_order",
    "workspace_records": "read_workspace",
    "experiment_ledger": "read_experiment",
    "workspace_experiments": "read_experiment",
    "propose_strategy": "start_backtest",
    "validate_idea": "start_idea_check",
    "analyze": "compute",
    "news": "read_news",
    "crypto_sentiment": "read_sentiment",
    "defi_overview": "read_defi",
    "treasury_yields": "read_yields",
    "web_search": "search_web",
    "news_search": "search_news",
    "x_posts": "read_x_posts",
    "search_trends": "read_search_trends",
    "fundamentals": "read_fundamentals",
    "suggest_memory": "save_memory",
}
ACTIONS = frozenset(ACTION.values()) | {
    "prepare_trade",
    "send_trade",
    "prepare_publish",
    "start_publish",
    "prepare_order_alert",
    "start_order_alert",
    "start_alert",
    "start_task",
    "control_task",
}
# The structured argument that names a ticker, per tool. Free-text queries never
# show: a short private search word can look like a ticker.
TICKERS = {
    "quote": "symbol",
    "price_history": "symbol",
    "fundamentals": "ticker",
    "market_snapshot": "coin",
    "candles": "coin",
    "funding_history": "coin",
    "order_book": "coin",
}


def wanted(request):
    return MEDIA in request.headers.get("accept", "")


def stage(call):
    """The stage of one tool call: actions waiting for a person are review, other
    actions (alerts, tasks, controls) are monitor. Unknown tools have none."""
    if call.tool_name != "prepare_action":
        return STAGE.get(call.tool_name)
    action = arguments(call).get("action")
    action = action if isinstance(action, dict) else {}
    kind = action.get("kind")
    armed = isinstance(kind, str) and dangerous(
        SimpleNamespace(kind=kind, side=action.get("side"))
    )
    return "review" if armed else "monitor"


def arguments(call):
    try:
        args = call.args_as_dict()
    except ValueError:
        return {}
    if not isinstance(args, dict):
        return {}
    try:
        if call.tool_name == "validate_idea":
            return args | {"idea": idea_object(args.get("idea"))}
        if call.tool_name == "propose_strategy":
            return args | {"plan": plan_object(args.get("plan"))}
    except ValueError:
        return {}
    return args


def described(call, approved):
    """The ACTIONS key and a safe ticker for one call, or None for unknown tools."""
    args, name = arguments(call), call.tool_name
    if name == "prepare_action":
        action = args.get("action") if isinstance(args.get("action"), dict) else {}
        kind, verb = action.get("kind"), "send" if approved else "prepare"
        if not isinstance(kind, str):
            return None
        if kind in TRADES:
            key = verb + "_trade"
        elif kind == "publish":
            key = ("start" if approved else "prepare") + "_publish"
        elif kind == "alert" and action.get("side"):
            key = ("start" if approved else "prepare") + "_order_alert"
        elif kind in ("alert", "task"):
            key = "start_" + kind
        elif kind in ("pause", "resume", "run", "delete"):
            key = "control_task"
        else:
            return None
        symbols = [action.get("symbol")]
    elif name in ACTION:
        key = ACTION[name]
        nested = (
            args.get("plan")
            if name == "propose_strategy"
            else args.get("idea")
            if name == "validate_idea"
            else None
        )
        nested = nested if isinstance(nested, dict) else {}
        listed = nested.get("symbols")
        symbols = listed if isinstance(listed, list) else [nested.get("symbol")]
        symbols = symbols + [args.get(TICKERS.get(name))]
    else:
        return None
    shown = [s for s in symbols if details.ticker(s)][:3]
    return key, " · ".join(dict.fromkeys(shown))


# Why a step failed: the reply's time or call budget, the call's arguments or
# permissions, a service, the data, or the paid-search limit.
REASONS = ("budget", "invalid", "unavailable", "data_issue", "limited")


def reason(part):
    """The REASONS word for a failed result. Never the error text."""
    if isinstance(part, RetryPromptPart):
        return "invalid"
    outcome = getattr(part, "outcome", "success")
    if outcome != "success":
        return {"interrupted": "budget", "failed": "unavailable"}.get(
            outcome, "invalid"
        )
    content = getattr(part, "content", None)
    content = content if isinstance(content, dict) else {}
    if content.get("reason") in REASONS:
        return content["reason"]
    kind = content.get("error")
    return kind if kind in ("unavailable", "data_issue") else "invalid"


def failed(part):
    """A retry, a failed or interrupted call, or a tool that answered with an error
    kind. A call the person declined is not a failure."""
    if isinstance(part, RetryPromptPart):
        return True
    if getattr(part, "outcome", "success") in ("failed", "interrupted", "retried"):
        return True
    content = getattr(part, "content", None)
    return isinstance(content, dict) and "error" in content


# A backtest or idea check shows a step only once the server lets it run: a draft
# still waiting for the user's terms or confirmation is not a failed action.
DRAFTED = frozenset({"propose_strategy", "validate_idea"})


def held(part):
    content = getattr(part, "content", None)
    return isinstance(content, dict) and content.get("held") is True


def unchecked(part):
    """Arguments refused before the tool ran: a validation error or a retry."""
    return (
        isinstance(part, RetryPromptPart) or getattr(part, "outcome", "") == "retried"
    )


def joined(*parts):
    """One detail from the accepted proposal and the call's result."""
    detail = {k: v for part in parts for k, v in part.get("detail", {}).items()}
    return {"detail": detail} if detail else {}


class Steps:
    """Each tool call as a numbered step: start, then done or failed."""

    def __init__(self, emit, approved=False):
        self.emit, self.approved, self.open, self.count = emit, approved, {}, 0
        # Shared with the run this stream starts: which drafted calls really began.
        self.running = set()
        tasks.RUNNING.set(self.running)

    def __call__(self, event):
        if isinstance(event, FunctionToolCallEvent):
            if event.tool_call_id in self.open:
                return
            about = described(event.part, self.approved)
            if not about:
                return
            proposing = event.part.tool_name == "prepare_action" and not self.approved
            if event.part.tool_name == "prepare_action":
                self.approved = False  # Only the first call was approved.
            key, symbol = about
            asked = details.requested(event.part.tool_name, arguments(event.part))
            # A new proposal's terms show only once the server accepted them.
            kept = asked if proposing else {}
            shown = {} if kept else asked
            start = {"action": key, "status": "start"} | shown
            start |= {"symbol": symbol} if symbol else {}
            if event.part.tool_name in DRAFTED:
                self.open[event.tool_call_id] = None, key, kept, start
                return
            self.count += 1
            self.open[event.tool_call_id] = self.count, key, kept, None
            self.emit({"step": self.count} | start)
        elif isinstance(event, FunctionToolResultEvent):
            step = self.open.pop(event.tool_call_id, None)
            if step and step[0] is None:
                # Held, or arguments sent back to the model to fix: nothing ran.
                if held(event.part) or unchecked(event.part):
                    return
                step = self.begin(step)
            if step:
                status = "failed" if failed(event.part) else "done"
                line = {"step": step[0], "action": step[1], "status": status}
                if status == "done":
                    line.update(
                        joined(step[2], details.completed(step[1], event.part.content))
                    )
                else:
                    line["reason"] = reason(event.part)
                self.emit(line)

    def begin(self, step):
        """Show a drafted call's start once it is known to have run."""
        _, key, kept, start = step
        self.count += 1
        self.emit({"step": self.count} | start)
        return self.count, key, kept, None

    def finish(self, reply=None, *, interrupted=False):
        """A call paused for review was prepared; any other open call was cut off,
        by the reply's time or usage limit, or by an error that ended the turn."""
        for call_id, step in self.open.items():
            if step[0] is None:
                if call_id not in self.running:
                    continue  # Refused before it began: nothing ran.
                step = self.begin(step)  # Cut off while running: never hidden.
            number, key, held, _ = step
            ready = not interrupted and key.startswith("prepare_")
            line = {
                "step": number,
                "action": key,
                "status": "done" if ready else "failed",
            }
            if ready:
                line.update(held)  # Paused for review: the server accepted the terms.
            else:
                line["reason"] = "unavailable" if interrupted else "budget"
            if ready and key == "prepare_trade" and reply:
                pending = reply.get("approval") or {}
                for card in reply.get("actions", []):
                    if (
                        pending.get("call") == call_id
                        and card.get("kind") == "trade"
                        and card.get("id") == pending.get("id")
                    ):
                        line.update(
                            joined(
                                held,
                                details.completed(
                                    key,
                                    {
                                        "status": card.get("state"),
                                        "spec": card.get("spec"),
                                    },
                                ),
                            )
                        )
                        break
            self.emit(line)
        self.open.clear()


def relay(*steps, text=None):
    """A Pydantic AI event handler that passes every event to each step in turn.
    Live text requires a read-only turn or a committed text channel."""

    async def handle(ctx, events):
        live = text is not None and not getattr(getattr(ctx, "deps", None), "writes", 0)
        async for event in events:
            # Describe the permitted notification, not an invented order. Only
            # change the progress copy, leaving the model transcript intact.
            if (
                isinstance(event, FunctionToolCallEvent)
                and event.part.tool_name == "prepare_action"
                and notification_only(
                    getattr(getattr(ctx, "deps", None), "question", "")
                )
            ):
                args = arguments(event.part)
                action = args.get("action")
                if isinstance(action, dict) and action.get("kind") == "alert":
                    part = replace(
                        event.part, args=args | {"action": action | {"side": None}}
                    )
                    event = replace(event, part=part)
            if live or (
                text is not None
                and getattr(getattr(ctx, "deps", None), "live_answer", False)
            ):
                text(event)
            for step in steps:
                step(event)

    return handle


class TextParts:
    """Answer text only, as it arrives. A new text part starts on a new paragraph."""

    def __init__(self, emit):
        self.emit, self.wrote, self.gap = emit, False, False

    def __call__(self, event):
        if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
            text, self.gap = event.part.content, self.wrote
        elif isinstance(event, PartDeltaEvent) and isinstance(
            event.delta, TextPartDelta
        ):
            text = event.delta.content_delta
        else:
            return
        if text:
            self.emit("\n\n" + text if self.gap else text)
            self.wrote, self.gap = True, False


text_parts = TextParts


def answer_text(emit):
    """A Pydantic AI event handler that passes on answer text only, as it arrives,
    on a turn offered nothing that writes.

    Reasoning, tool names, arguments and results are other event and part types, so
    they never reach `emit`."""
    return relay(text=text_parts(emit))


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

    def finish(self, reply=None, *, interrupted=False):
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


def ndjson(work, approved=False, *, stream_text=True):
    """Stream one chat turn. `work(events)` runs it and returns the reply.
    `approved` marks a stream that continues a run the person just approved."""
    queue = asyncio.Queue()

    put = queue.put_nowait

    async def turn():
        try:
            progress = Progress(
                lambda s, status: put(
                    {"type": "progress", "stage": s, "status": status}
                )
            )
            steps = Steps(lambda line: put({"type": "progress"} | line), approved)
            text = text_parts(lambda t: put({"type": "delta", "text": t}))
            # Control wording is only authoritative after validating the entire set.
            handler = relay(progress, steps, text=text if stream_text else None)
            reply = jsonable_encoder(await work(handler))
            progress.finish()
            steps.finish(reply)
            if stream_text and not text.wrote and reply.get("answer"):
                put({"type": "delta", "text": reply["answer"]})  # Checked text only.
            put({"type": "done", "reply": reply})
        except Exception as exc:
            progress.finish()
            steps.finish(interrupted=True)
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
