"""Let the model commit to a read-only final answer inside the current stream."""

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
            async for event in events:
                part = getattr(event, "part", None)
                if isinstance(part, ToolCallPart) or (
                    isinstance(event, PartDeltaEvent)
                    and isinstance(event.delta, ToolCallPartDelta)
                ):
                    if deps.live_answer:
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
                    if len(head) < len(PREFIX) and PREFIX.startswith(head):
                        continue
                    if not head.startswith(PREFIX):
                        head = None
                        continue
                    deps.live_answer = True
                    chunk = final_text(head)
                if not started:
                    chunk = chunk.lstrip()
                    if not chunk:
                        continue
                    started = True
                    yield PartStartEvent(index=event.index, part=TextPart(chunk))
                else:
                    yield event

        await handler(ctx, filtered())

    return handle
