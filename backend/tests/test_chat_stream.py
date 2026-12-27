"""Streamed chat replies: real model deltas only, tools run once, done is authoritative.

No provider calls: GLM is a fixture HTTP transport and other models are scripted."""

import asyncio
import json
from uuid import UUID

import httpx2
from fastapi import HTTPException
from pydantic_ai.messages import (
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ThinkingPart,
    ThinkingPartDelta,
    ToolCallPart,
    ToolCallPartDelta,
)
from pydantic_ai.models.function import (
    DeltaThinkingPart,
    DeltaToolCall,
    FunctionModel,
)
from test_research import trading

from app import agent, reads, research, streaming
from app.errors import Conflict

ORDER = dict(kind="order", symbol="ETH", side="buy", usd=100)


def streamed(monkeypatch, *replies):
    """A streaming stand-in model: each reply is the chunks of one response."""
    seen = []

    async def stream(messages, info):
        seen.append(messages)
        for chunk in replies[min(len(seen), len(replies)) - 1]:
            yield chunk

    model = FunctionModel(stream_function=stream)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model))
    return seen


def tool(name, **args):
    return {1: DeltaToolCall(name, json.dumps(args), tool_call_id="call-1")}


def thinking(text):
    return {0: DeltaThinkingPart(content=text)}


async def lines(response):
    return [json.loads(line) async for line in response.body_iterator]


def sse(*deltas, finish="stop"):
    """A GLM chat.completion.chunk stream, as its OpenAI-compatible API sends it."""
    chunks = [{"choices": [{"index": 0, "delta": d}]} for d in deltas]
    chunks.append({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
    body = "".join(
        "data: "
        + json.dumps(c | {"id": "x", "object": "chat.completion.chunk", "created": 0})
        + "\n\n"
        for c in chunks
    )
    return httpx2.Response(
        200,
        content=(body + "data: [DONE]\n\n").encode(),
        headers={"content-type": "text/event-stream"},
    )


def test_glm_writer_streams_answer_text_without_reasoning_or_tool_arguments(
    monkeypatch,
):
    sent = []
    replies = [
        sse(
            {"role": "assistant", "reasoning_content": "private plan"},
            {"content": "Checking "},
            {"content": "ETH."},
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "quote", "arguments": '{"symbol":'},
                    }
                ]
            },
            {"tool_calls": [{"index": 0, "function": {"arguments": '"ETH"}'}}]},
            finish="tool_calls",
        ),
        sse({"role": "assistant", "content": "ETH is "}, {"content": "2000."}),
    ]

    def glm_api(request):
        sent.append(json.loads(request.content))
        return replies[len(sent) - 1]

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(glm_api))
    model = agent.glm("glm-5.4", "key", "https://glm.invalid/v4", client)
    built = agent.build(model, agent.settings("glm-5.4"))
    monkeypatch.setattr(agent, "assistant", lambda: built)
    monkeypatch.setattr(reads, "TOOL_BUDGET", 1)  # One read, then the answer only.
    price = {"symbol": "ETH", "price": 2000, "source": "fixture quote"}
    monkeypatch.setattr(reads.tools, "quote", lambda symbol: price)
    out = []
    events = streaming.answer_text(out.append)
    done = asyncio.run(agent.ask("ETH?", [], owner="u", session="s", events=events))
    assert done.answer == "ETH is 2000." and done.reads == [price]
    # Each chunk arrives as its own delta; reasoning and tool arguments never do.
    assert out == ["Checking ", "ETH.", "\n\nETH is ", "2000."]
    assert all(r["stream"] is True for r in sent)
    assert sent[0]["thinking"] == {"type": "enabled"} and "quote" in str(sent[0])
    # The streamed answer request takes Writer's path: no thinking, none sent back.
    assert sent[1]["thinking"] == {"type": "disabled"}
    assert "private plan" not in json.dumps(sent[1])
    assert not {t["function"]["name"] for t in sent[1]["tools"]} & set(
        reads.TOOLS.tools
    )


def test_answer_text_passes_on_text_only():
    out = []
    events = [
        PartStartEvent(index=0, part=ThinkingPart("weigh the risk")),
        PartDeltaEvent(
            index=0, delta=ThinkingPartDelta(content_delta="more reasoning")
        ),
        PartStartEvent(index=1, part=TextPart("Hel")),
        PartDeltaEvent(index=1, delta=TextPartDelta("lo")),
        PartStartEvent(index=2, part=ToolCallPart("prepare_action", {"usd": 100})),
        PartDeltaEvent(index=2, delta=ToolCallPartDelta(args_delta='{"usd": 1')),
        PartStartEvent(index=3, part=TextPart("")),
        PartDeltaEvent(index=3, delta=TextPartDelta("Done")),
    ]

    async def feed():
        for e in events:
            yield e

    asyncio.run(streaming.answer_text(out.append)(None, feed()))
    assert out == ["Hel", "lo", "\n\nDone"]


def test_streamed_approval_pauses_then_resumes_once(monkeypatch):
    runs, sent, declined = trading(monkeypatch)
    streamed(
        monkeypatch,
        [
            thinking("size it"),
            "I'll place ",
            "the order.",
            tool("prepare_action", action=ORDER),
        ],
        ["Filled ", "at 2000."],
    )
    out = []
    done = asyncio.run(
        agent.ask(
            "buy $100 of ETH",
            [],
            owner="u",
            session="s",
            events=streaming.answer_text(out.append),
        )
    )
    # The run pauses with the dialog; the preamble streamed and nothing was sent.
    assert done.approval["run"] == "run-0" and done.approval["id"] == "trade-1"
    assert "".join(out) == done.answer == "I'll place the order." and not sent
    assert not any("usd" in t or "size it" in t for t in out)
    out.clear()
    resumed = asyncio.run(
        agent.resume("u", "run-0", True, events=streaming.answer_text(out.append))
    )
    assert sent == ["trade-1"] and out == ["Filled ", "at 2000."]
    assert resumed.answer == "Filled at 2000." and not resumed.approval
    # Deciding the same run again is refused and sends nothing.
    try:
        asyncio.run(agent.resume("u", "run-0", True))
    except Conflict:
        pass
    else:
        raise AssertionError("second decision accepted")
    assert sent == ["trade-1"] and not declined


def test_stream_lines_end_with_the_reply_or_the_json_routes_error(monkeypatch):
    monkeypatch.setattr(agent, "waiting", set())

    async def answer(events):
        async def feed():
            yield PartStartEvent(index=0, part=TextPart("Hi"))

        await events(None, feed())
        return {"answer": "Hi", "id": UUID(int=1)}

    async def fails(exc):
        async def work(events):
            async def feed():
                yield PartStartEvent(index=0, part=TextPart("Partial"))

            await events(None, feed())
            raise exc

        return await lines(
            streaming.ndjson(lambda e: research.guarded("u", lambda: work(e)))
        )

    async def ok():
        return await lines(streaming.ndjson(answer))

    assert asyncio.run(ok()) == [
        {"type": "delta", "text": "Hi"},
        {
            "type": "done",
            "reply": {"answer": "Hi", "id": str(UUID(int=1))},
        },
    ]
    # Provider failures keep the JSON route's status and never leak their message.
    leaked = asyncio.run(fails(RuntimeError("Bearer sk-secret rejected")))
    assert leaked == [
        {"type": "delta", "text": "Partial"},
        {
            "type": "error",
            "status": 502,
            "detail": "GLM response unavailable or invalid",
        },
    ]
    assert asyncio.run(fails(Conflict("Already decided")))[-1] == {
        "type": "error",
        "status": 409,
        "detail": "Already decided",
    }
    limited = HTTPException(429, "GLM quota or rate limit")
    assert asyncio.run(fails(limited))[-1]["status"] == 429


def test_a_disconnected_stream_still_finishes_its_turn_once(monkeypatch):
    monkeypatch.setattr(agent, "waiting", set())
    finished = []

    async def main():
        gate = asyncio.Event()

        async def work(events):
            async def feed():
                yield PartStartEvent(index=0, part=TextPart("Working"))

            await events(None, feed())
            await gate.wait()
            finished.append("turn")
            return {"answer": "Working"}

        response = streaming.ndjson(lambda e: research.guarded("u", lambda: work(e)))
        body = response.body_iterator
        assert json.loads(await anext(body)) == {"type": "delta", "text": "Working"}
        await body.aclose()  # The client went away mid-reply.
        # A retry while the turn still runs is refused instead of running it twice.
        retry = await lines(
            streaming.ndjson(lambda e: research.guarded("u", lambda: work(e)))
        )
        assert retry == [
            {
                "type": "error",
                "status": 429,
                "detail": "Your previous question is still being answered",
            }
        ]
        gate.set()
        await asyncio.gather(*streaming.running)
        assert finished == ["turn"] and not streaming.running and not agent.waiting

    asyncio.run(main())
