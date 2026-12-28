"""Let the model commit to a read-only final answer inside the current stream."""

import re
from dataclasses import replace

from pydantic_ai.messages import (
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ToolCallPart,
    ToolCallPartDelta,
)

PREFIX = "[[answer]]"
INSTRUCTIONS = """Streaming protocol: for an ordinary text-only answer (including a
greeting, explanation, or a final research answer after reads), begin with the exact
line [[answer]] then a newline and your answer. This permanently ends tool access.
Use this only for informational text, never to claim an action or card, never
alongside a tool call. If you need tools, call them first without any preamble.
For actions, reviews and ask_details, do not use the marker at any point."""


class MixedReply(Exception):
    """A promised text-only answer cannot turn into a tool call."""


# Only the server can attest to execution. Inspect outgoing prose only. This
# guard cannot select a tool, infer user intent, create a card or permit a write.
RECEIPT = re.compile(
    r"已(?:经)?(?:成功|全部|部分)?(?:成交|下单|执行|启动|送单|挂单|提交|买入|卖出)|"
    r"杠杆已调整|(?:order|trade|already)(?:has|been|was|is|already|fully|partially)*"
    r"(?:placed|filled|executed|submitted)|"
    r"(?:i|we)(?:have)?(?:bought|sold|(?:placed|executed|submitted)(?:the|your|an)order)"
)
DEFINITION = re.compile(r'^[”’"\x27]?(?:means?|refersto|表示|指的是|是指|的意思)')


def check_receipt(text):
    compact = re.sub(r"[\s*_\u200b]+", "", text.casefold())
    for match in RECEIPT.finditer(compact):
        if not DEFINITION.match(compact[match.end() :]):
            raise MixedReply
    return compact[-64:]


def final_text(answer):
    return answer.lstrip().removeprefix(PREFIX).lstrip()


def channel(handler, deps, read_tools):
    """Inspect only the leading protocol line, never the user's words.

    A previous write, even a failed one, locks this turn to checked server text.
    Interrupt a late tool at the model event boundary, before its dispatch.
    """
    blocked = False

    async def handle(ctx, events):
        async def filtered():
            nonlocal blocked
            head = ""
            started = False
            tail = pending = ""
            async for event in events:
                part = getattr(event, "part", None)
                if isinstance(part, ToolCallPart) or (
                    isinstance(event, PartDeltaEvent)
                    and isinstance(event.delta, ToolCallPartDelta)
                ):
                    if deps.live_answer or head == PREFIX:
                        raise MixedReply
                    if (
                        isinstance(part, ToolCallPart)
                        and part.tool_name not in read_tools
                    ):
                        blocked = True
                    head = None
                if isinstance(event, PartStartEvent) and isinstance(part, TextPart):
                    chunk = part.content
                elif isinstance(event, PartDeltaEvent) and isinstance(
                    event.delta, TextPartDelta
                ):
                    chunk = event.delta.content_delta
                else:
                    yield event
                    continue
                if blocked:
                    continue
                if not deps.live_answer:
                    if head is None:
                        continue
                    head = (head + chunk).lstrip()
                    if PREFIX.startswith(head) or head == PREFIX + "\r":
                        continue
                    if not head.startswith((PREFIX + "\n", PREFIX + "\r\n")):
                        head = None
                        continue
                    deps.live_answer = True
                    chunk = final_text(head)
                # Wait for the remainder of a short status clause. Never flash
                # a partial execution receipt while waiting for its last token.
                pending += chunk
                if (
                    len(pending) < 48
                    and not re.search(r"[。！？.!?\n]", pending)
                    and re.search(
                        r"已|杠杆|order|trade|already|\b(?:i|we)\b",
                        tail[-8:] + pending,
                        re.I,
                    )
                ):
                    continue
                chunk, pending = pending, ""
                tail = check_receipt(tail + chunk)
                if not started:
                    chunk = chunk.lstrip()
                    if not chunk:
                        continue
                    started = True
                    yield PartStartEvent(index=event.index, part=TextPart(chunk))
                elif isinstance(event, PartDeltaEvent):
                    yield replace(event, delta=TextPartDelta(chunk))
                else:
                    yield replace(event, part=TextPart(chunk))
            if pending:
                check_receipt(tail + pending)
                if started:
                    yield PartDeltaEvent(index=0, delta=TextPartDelta(pending))
                else:
                    yield PartStartEvent(index=0, part=TextPart(pending))

        await handler(ctx, filtered())

    return handle
