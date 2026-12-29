"""Streamed chat replies: real model deltas only, tools run once, done is authoritative.

No provider calls: GLM is a fixture HTTP transport and other models are scripted."""

import asyncio
import json
from uuid import UUID

import httpx2
from fastapi import HTTPException
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    RetryPromptPart,
    TextPart,
    TextPartDelta,
    ThinkingPart,
    ThinkingPartDelta,
    ToolCallPart,
    ToolCallPartDelta,
    ToolReturnPart,
)
from pydantic_ai.models.function import (
    DeltaThinkingPart,
    DeltaToolCall,
    FunctionModel,
)

from app.api import research
from app.conversation import agent, reads, streaming, tasks
from app.errors import Conflict
from tests.support.models import trading
from tests.support.streaming import step, streamed, tool

ORDER = dict(kind="order", symbol="ETH", side="buy", usd=100)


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
    # A why-question is offered nothing that writes, so its text streams live.
    question = "Why is ETH where it is?"
    done = asyncio.run(agent.ask(question, [], owner="u", session="s", events=events))
    assert done.answer == "ETH is 2000." and done.reads == [price]
    # Each chunk arrives as its own delta; reasoning and tool arguments never do.
    assert out == ["Checking ", "ETH.", "\n\nETH is ", "2000."]
    assert all(r["stream"] is True for r in sent)
    # The first request only picks tools, so it skips thinking too.
    assert sent[0]["thinking"] == {"type": "disabled"} and "quote" in str(sent[0])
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
    # The run pauses with the dialog. This turn can write, so no model text streams
    # and the answer is the server's; nothing was sent.
    assert done.approval["run"] == "run-0" and done.approval["id"] == "trade-1"
    assert out == [] and done.answer == agent.WAITING and not sent
    resumed = asyncio.run(
        agent.resume("u", "run-0", True, events=streaming.answer_text(out.append))
    )
    assert sent == ["trade-1"] and out == []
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


def progress(stage, status):
    return {"type": "progress", "stage": stage, "status": status}


def test_steps_name_each_call_in_safe_words_only():
    out = []
    steps = streaming.Steps(out.append)
    calls = [
        ("quote", {"symbol": "ETH"}),
        ("news", {"query": "Nvidia earnings call"}),
        ("web_search", {"query": "my secret plan"}),
        ("find_market", {"query": "xyz:NVDA"}),
        ("find_market", {"query": "divorce"}),
        ("news", {"query": "mylawyer"}),
        ("candles", {"coin": "ETH<script>"}),
        ("fundamentals", {"ticker": "A" * 25}),
        ("validate_idea", {"idea": {"symbols": ["BTC", "ETH", "ETH", "x y", "SOL"]}}),
        ("propose_strategy", {"plan": {"symbol": "^NDX", "code": "secret"}}),
        ("prepare_action", {"action": ORDER}),
        ("prepare_action", {"action": dict(kind="alert", symbol="ETH", side="buy")}),
        ("prepare_action", {"action": dict(kind="alert", symbol="ETH")}),
        ("prepare_action", {"action": dict(kind="task", query="private")}),
        ("prepare_action", {"action": dict(kind="pause", target="t")}),
        ("prepare_action", {"action": dict(kind="publish", target="t")}),
        ("prepare_action", {"action": dict(kind="made_up")}),
        ("prepare_action", "{not json"),
        ("made_up", {"symbol": "ETH"}),
        ("suggest_memory", {"suggestion": {"body": "I like ETH"}}),
    ]
    for i, (name, args) in enumerate(calls):
        steps(FunctionToolCallEvent(ToolCallPart(name, args, tool_call_id=f"c{i}")))
        alert = isinstance(args, dict) and args.get("action", {}).get("kind") == "alert"
        if name in streaming.DRAFTED:
            # A backtest or idea check shows its step once the server ran it.
            ran = ToolReturnPart(name, {"status": "running"}, tool_call_id=f"c{i}")
            steps(FunctionToolResultEvent(ran))
        elif alert:
            steps.running.add(f"c{i}")  # Let through; its step shows when it ends.
    out[:] = [e for e in out if e["status"] == "start"]
    starts = [(e["action"], e.get("symbol")) for e in out]
    assert starts == [
        ("check_price", "ETH"),
        ("read_news", None),
        ("search_web", None),
        # Search words never show, even short ones that look like tickers.
        ("find_hyperliquid_market", None),
        ("find_hyperliquid_market", None),
        ("read_news", None),
        ("read_candles", None),
        ("read_fundamentals", None),
        ("start_idea_check", "BTC · ETH"),
        ("start_backtest", "^NDX"),
        ("prepare_trade", "ETH"),
        ("start_task", None),
        ("control_task", None),
        ("prepare_publish", None),
        ("save_memory", None),
    ]
    assert [e["step"] for e in out] == list(range(1, 16))
    assert {e["action"] for e in out} <= streaming.ACTIONS
    shown = json.dumps(out)
    hidden = ("secret", "private", "Nvidia", "like", "c1", "NVDA", "divorce", "lawyer")
    assert not any(w in shown for w in hidden)

    out.clear()
    fail = {"error": "unavailable", "detail": "provider said something private"}
    steps(FunctionToolResultEvent(ToolReturnPart("quote", {"price": 1}, "c0")))
    steps(FunctionToolResultEvent(ToolReturnPart("news", fail, tool_call_id="c1")))
    retry = ToolReturnPart("web_search", "bad", tool_call_id="c2", outcome="retried")
    steps(FunctionToolResultEvent(retry))
    steps(FunctionToolResultEvent(ToolReturnPart("quote", {"price": 1}, "c0")))
    steps(FunctionToolResultEvent(ToolReturnPart("made_up", "ok", "c18")))
    assert out == [
        {
            "step": 1,
            "action": "check_price",
            "status": "done",
            "detail": {"price": "1"},
        },
        {"step": 2, "action": "read_news", "status": "failed", "reason": "unavailable"},
        {"step": 3, "action": "search_web", "status": "failed", "reason": "invalid"},
    ]
    out.clear()
    steps.finish()
    steps.finish()
    # Prepared for review counts as done; a read cut off by the time limit failed.
    done = {e["action"]: e["status"] for e in out}
    assert done["prepare_trade"] == done["prepare_publish"] == "done"
    assert done["prepare_order_alert"] == "done"
    assert done["find_hyperliquid_market"] == done["start_alert"] == "failed"
    # The two alerts that got past the server show their start, then the end.
    assert "check_price" not in done and len(out) == 14
    cut = {e["reason"] for e in out if e["status"] == "failed"}
    assert cut == {"budget"} and all(
        "reason" not in e for e in out if e["status"] == "done"
    )


def test_an_approved_stream_sends_only_the_approved_call():
    out = []
    steps = streaming.Steps(out.append, approved=True)
    for i, action in enumerate(
        [dict(kind="publish", target="t"), dict(kind="alert", symbol="ETH")]
    ):
        call = ToolCallPart("prepare_action", {"action": action}, tool_call_id=str(i))
        steps(FunctionToolCallEvent(call))
    # A new alert after the approved call shows once the server lets it run.
    assert [e["action"] for e in out] == ["start_publish"]
    again = streaming.Steps(out.append, approved=True)
    call = ToolCallPart("prepare_action", {"action": ORDER}, tool_call_id="x")
    again(FunctionToolCallEvent(call))
    assert out[-1]["action"] == "send_trade"


def test_every_agent_tool_has_a_progress_stage(monkeypatch):
    names = []

    def answer(messages, info):
        names.extend(t.name for t in info.function_tools)
        return ModelResponse(parts=[TextPart("ok")])

    monkeypatch.setattr(agent, "assistant", lambda: agent.build(FunctionModel(answer)))
    asyncio.run(agent.ask("hi", [], owner="u", session="s"))
    assert "workspace_experiments" not in names
    asyncio.run(
        agent.ask("review my experiments", [], {"workspaceExperiments": {"items": []}})
    )
    # A new tool must be given a stage; a removed one must leave the table.
    assert set(names) == set(streaming.STAGE) | {"prepare_action"}


def test_progress_stage_comes_from_the_action_kind_only():
    def of(action):
        return streaming.stage(ToolCallPart("prepare_action", {"action": action}))

    assert of(ORDER) == of(dict(kind="publish", target="x")) == "review"
    assert of(dict(kind="alert", symbol="ETH", side="buy", usd=20)) == "review"
    assert of(dict(kind="alert", symbol="ETH", threshold=1900)) == "monitor"
    assert of(dict(kind="task", query="ETH", source="X")) == of({}) == "monitor"
    assert streaming.stage(ToolCallPart("prepare_action", "{not json")) == "monitor"
    assert streaming.stage(ToolCallPart("validate_idea", "{}")) == "experiment"
    assert streaming.stage(ToolCallPart("made_up", "{}")) is None


def test_parallel_calls_share_one_stage_and_finish_closes_paused_ones():
    out = []
    steps = streaming.Progress(lambda s, status: out.append((s, status)))

    def call(name, key):
        steps(FunctionToolCallEvent(ToolCallPart(name, "{}", tool_call_id=key)))

    def result(name, key):
        steps(FunctionToolResultEvent(ToolReturnPart(name, "ok", tool_call_id=key)))

    call("quote", "a")
    call("candles", "b")
    call("news", "c")
    call("made_up", "d")
    result("quote", "a")
    result("made_up", "d")
    result("news", "c")
    result("candles", "b")
    result("candles", "b")  # A repeated result closes nothing twice.
    call("quote", "e")
    call("prepare_action", "f")  # Paused for approval: no result.
    result("quote", "e")
    steps.finish()
    steps.finish()
    assert out == [
        ("market", "start"),
        ("research", "start"),
        ("research", "done"),
        ("market", "done"),
        ("market", "start"),
        ("monitor", "start"),
        ("market", "done"),
        ("monitor", "done"),
    ]


def test_ndjson_shows_tool_stages_without_tool_details(monkeypatch):
    runs, sent, declined = trading(monkeypatch)
    price = {"symbol": "ETH", "price": 2000, "source": "fixture"}
    monkeypatch.setattr(reads.tools, "quote", lambda symbol: price)
    look = DeltaToolCall("quote", json.dumps({"symbol": "ETH"}), tool_call_id="q1")
    streamed(
        monkeypatch,
        [thinking("private plan"), {1: look}],
        ["I'll place ", "the order.", tool("prepare_action", action=ORDER)],
        ["Filled."],
    )

    async def turn(run, approved=False):
        async def work(events):
            done = await run(events)
            return {"answer": done.answer, "waiting": bool(done.approval)}

        return await lines(streaming.ndjson(work, approved))

    asked = asyncio.run(
        turn(
            lambda e: agent.ask("buy $100 of ETH", [], owner="u", session="s", events=e)
        )
    )
    eth = {"symbol": "ETH"}
    assert asked == [
        progress("market", "start"),
        step(1, "check_price", "start") | eth,
        progress("market", "done"),
        step(1, "check_price", "done") | {"detail": {"price": "2000"}},
        progress("review", "start"),
        # The proposal's terms show only once the server accepted them.
        step(2, "prepare_trade", "start") | eth,
        # Paused for review: the order was prepared, nothing was sent.
        progress("review", "done"),
        step(2, "prepare_trade", "done") | {"detail": {"side": "buy", "usd": "100"}},
        # The model's words beside the card are held; only the server's text shows.
        {"type": "delta", "text": agent.WAITING},
        {"type": "done", "reply": {"answer": agent.WAITING, "waiting": True}},
    ]
    assert not sent
    resumed = asyncio.run(
        turn(lambda e: agent.resume("u", "run-0", True, events=e), approved=True)
    )
    assert resumed == [
        progress("review", "start"),
        step(1, "send_trade", "start")
        | eth
        | {"detail": {"side": "buy", "usd": "100"}},
        progress("review", "done"),
        step(1, "send_trade", "done")
        | {"detail": {"state": "filled", "price": "2000"}},
        {"type": "delta", "text": "Filled."},
        {"type": "done", "reply": {"answer": "Filled.", "waiting": False}},
    ]
    assert sent == ["trade-1"]
    shown = json.dumps(asked + resumed)
    assert not any(
        word in shown
        for word in (
            "quote",
            "prepare_action",
            "private plan",
            "fixture",
            "trade-1",
            "q1",
        )
    )


def test_parallel_steps_pair_market_results_without_echoing_queries_or_payloads():
    out = []
    steps = streaming.Steps(out.append)
    private = "0x" + "a" * 40
    for key in ("a", "b"):
        steps(
            FunctionToolCallEvent(
                ToolCallPart(
                    "find_market",
                    {"query": "private", "plan": {"symbol": "LEAK"}},
                    tool_call_id=key,
                )
            )
        )
    for key, symbol in (("b", "xyz:NVDA"), ("a", "@107")):
        result = dict(
            query="private",
            matches=[
                {"coin": symbol, "name": "private"},
                {"coin": private},
                {"coin": "api_key"},
                {"coin": "bad\n"},
            ],
        )
        steps(FunctionToolResultEvent(ToolReturnPart("find_market", result, key)))
    assert [line["step"] for line in out] == [1, 2, 2, 1]
    assert out[2]["detail"] == {"matches": ["xyz:NVDA"], "count": 1}
    assert out[3]["detail"]["matches"] == ["@107"]
    assert not any(
        word in json.dumps(out)
        for word in (private, "private", "LEAK", "api_key", "bad")
    )
    steps(
        FunctionToolCallEvent(
            ToolCallPart(
                "candles",
                dict(coin="xyz:NVDA", bars=24, interval="1h"),
                tool_call_id="a",
            )
        )
    )
    steps(
        FunctionToolResultEvent(
            ToolReturnPart(
                "candles", dict(candles=[dict(close="103.07", extra=private)]), "a"
            )
        )
    )
    assert out[-2]["detail"] == {"bars": 24, "interval": "1h"}
    assert out[-1]["detail"] == {"count": 1, "price": "103.07"}
    steps(
        FunctionToolCallEvent(
            ToolCallPart("quote", dict(symbol=private), tool_call_id="q")
        )
    )
    steps(
        FunctionToolResultEvent(
            ToolReturnPart("quote", dict(price="0.1 sensitive"), "q")
        )
    )
    assert out[-2] == {"step": 4, "action": "check_price", "status": "start"}
    assert out[-1] == {"step": 4, "action": "check_price", "status": "done"}


def test_idea_window_without_hypothesis_or_titles():
    out = []
    steps = streaming.Steps(out.append)
    for name, args in [
        (
            "validate_idea",
            dict(idea=json.dumps(dict(symbols=["ETH"], days=60, title="private"))),
        ),
        (
            "propose_strategy",
            dict(plan=dict(symbol="ETH", days=60, condition="private")),
        ),
    ]:
        steps(FunctionToolCallEvent(ToolCallPart(name, args, tool_call_id=name)))
        steps(FunctionToolResultEvent(ToolReturnPart(name, {"status": "ok"}, name)))
        start = out[-2]
        assert start["status"] == "start" and start["detail"] == {"days": 60}
        assert start["symbol"] == "ETH"
    assert "private" not in str(out)


def test_a_draft_waiting_for_the_user_shows_no_step():
    out = []
    steps = streaming.Steps(out.append)
    waiting = {"held": True, "error": "clarification_required", "detail": "Confirm"}
    failing = {"error": "data_issue", "detail": "Empty rows"}
    for key, result in (("a", waiting), ("b", failing)):
        call = ToolCallPart("propose_strategy", {"plan": {}}, tool_call_id=key)
        steps(FunctionToolCallEvent(call))
        steps(FunctionToolResultEvent(ToolReturnPart("propose_strategy", result, key)))
    # Arguments sent back to the model to fix did not run either.
    call = ToolCallPart("propose_strategy", {"plan": {}}, tool_call_id="r")
    steps(FunctionToolCallEvent(call))
    retry = RetryPromptPart(
        "days: field required", tool_name="propose_strategy", tool_call_id="r"
    )
    steps(FunctionToolResultEvent(retry))
    # A real failure still shows; waiting for the user is not a failure.
    assert [(e["step"], e["status"]) for e in out] == [(1, "start"), (1, "failed")]
    # Cut off before it began (arguments refused, then the reply ended): no step.
    steps(FunctionToolCallEvent(ToolCallPart("validate_idea", {}, tool_call_id="x")))
    steps(FunctionToolCallEvent(ToolCallPart("validate_idea", {}, tool_call_id="c")))
    tasks.running("c")
    steps.finish()
    assert out[-2:] == [
        {"step": 2, "action": "start_idea_check", "status": "start"},
        {
            "step": 2,
            "action": "start_idea_check",
            "status": "failed",
            "reason": "budget",
        },
    ]
