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
# What a card created in this reply cannot mean: a trade. Starting a plain alert
# or an idea check is the card's own outcome and may be said.
TRADED = re.compile(
    r"已(?:经)?(?:成功|全部|部分)?(?:成交|下单|送单|挂单|买入|卖出)|"
    r"杠杆已调整|(?:order|trade)(?:has|been|was|is|already|fully|partially)*"
    r"(?:placed|filled|executed|submitted)|"
    r"(?:i|we)(?:have)?(?:bought|sold|(?:placed|executed|submitted)(?:the|your|an)order)"
)
DEFINITION = re.compile(r'^[”’"\x27]?(?:means?|refersto|表示|指的是|是指|的意思)')
# What any order of a kind does: "a limit order is filled at ...". Present tense
# after an indefinite article only; "your order is filled" is still a receipt.
GENERAL = re.compile(
    r"(?<![a-z])an? (?:[a-z-]+ ){0,3}(?:order|trade) is "
    r"(?:placed|filled|executed|submitted)$"
)


def check_receipt(text, seen=0, pattern=RECEIPT):
    """Return the tail for the next chunk. Matches ending in its first `seen`
    characters were checked before, when their preceding words were present."""
    spaced = re.sub(r"\s+", " ", re.sub(r"[*_\u200b]+", "", text.casefold()))
    where = [i for i, c in enumerate(spaced) if c != " "]
    compact = "".join(spaced[i] for i in where)
    for match in pattern.finditer(compact):
        end = where[match.end() - 1] + 1
        if (
            end > seen
            and not DEFINITION.match(compact[match.end() :])
            and not GENERAL.search(spaced[:end])
        ):
            raise MixedReply
    return spaced[-96:]


def final_text(answer):
    return answer.lstrip().removeprefix(PREFIX).lstrip()


def channel(handler, deps, read_tools):
    """Inspect only the leading protocol line, never the user's words.

    A previous write, even a failed one, locks this turn to checked server text.
    So does a reading of the message as about monitor controls, or no reading:
    the first word waits for the reading. Interrupt a late tool at the model
    event boundary, before its dispatch.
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
                    if deps.task and await deps.task.held():
                        # The reading decides before the first word is shown: a
                        # message about controls, or one that could not be read,
                        # gets only the server's checked text, at the end.
                        blocked = True
                        continue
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
                tail = check_receipt(tail + chunk, len(tail))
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
                check_receipt(tail + pending, len(tail))
                if started:
                    yield PartDeltaEvent(index=0, delta=TextPartDelta(pending))
                else:
                    yield PartStartEvent(index=0, part=TextPart(pending))

        await handler(ctx, filtered())

    return handle
