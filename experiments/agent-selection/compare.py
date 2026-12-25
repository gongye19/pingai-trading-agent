"""Compare saved approval round trips with local fakes only. No model credentials required."""

import asyncio
import json
import os
import tempfile

os.environ["PYDANTIC_AI_NO_VERSION_CHECK"] = "1"
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
from typing import TypedDict

from agents import (
    Agent,
    Model,
    ModelResponse,
    Runner,
    RunState,
    Usage,
    function_tool,
    set_tracing_disabled,
)
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)
from pydantic_ai import Agent as PA
from pydantic_ai import DeferredToolRequests, DeferredToolResults
from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.messages import ModelResponse as PResp
from pydantic_ai.models.function import FunctionModel

set_tracing_disabled(True)


class State(TypedDict, total=False):
    op: str
    ok: bool
    receipt: str


class Domain:
    """Shared toy command handler. All three runs use the same guard."""

    def __init__(self):
        self.rev = 4
        self.outcomes = []
        self.allowed = True
        self.events = []
        self.receipts = {}
        self.probes = 0
        self.calls = 0

    def apply(self, op):
        self.probes += 1
        assert op == "ETH-4"
        result = self.guarded(op)
        self.outcomes.append(result)
        return result

    def guarded(self, op):
        if not self.allowed:
            return "denied"
        if op in self.receipts:
            return self.receipts[op]
        if self.rev != 4:
            return "conflict"
        self.events.append("ETH-only")
        self.rev += 1
        self.receipts[op] = "applied"
        return "applied"

    def mutate(self, case):
        if case == "stale":
            self.rev = 5
        if case == "revoked":
            self.allowed = False


class OAStub(Model):
    def __init__(self, d):
        self.d = d

    async def get_response(self, *args, **kwargs):
        self.d.calls += 1
        if self.d.calls == 1:
            item = ResponseFunctionToolCall(
                name="apply_change",
                arguments='{"op":"ETH-4"}',
                call_id="call_1",
                type="function_call",
            )
        else:
            item = ResponseOutputMessage(
                id="msg1",
                type="message",
                role="assistant",
                status="completed",
                content=[
                    ResponseOutputText(type="output_text", text="done", annotations=[])
                ],
            )
        return ModelResponse(output=[item], usage=Usage(), response_id=None)

    async def stream_response(self, *a, **kw):
        raise NotImplementedError


async def oa(d, case):
    @function_tool(needs_approval=True)
    def apply_change(op: str) -> str:
        return d.apply(op)

    a = Agent(name="test", tools=[apply_change], model=OAStub(d))
    first = await Runner.run(a, "proposal")
    assert len(first.interruptions) == 1 and not d.events
    data = json.dumps(first.to_state().to_json())
    d.mutate(case)
    for i in range(2 if case == "duplicate" else 1):
        state = await RunState.from_json(a, json.loads(data))
        item = state.get_interruptions()[0]
        if case == "reject":
            state.reject(item)
        else:
            state.approve(item)
        await Runner.run(a, state)


async def pa(d, case):
    def model(messages, info):
        d.calls += 1
        if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
            return PResp(parts=[TextPart("done")])
        return PResp(
            parts=[ToolCallPart("apply_change", {"op": "ETH-4"}, tool_call_id="call_1")]
        )

    a = PA(FunctionModel(model), output_type=[str, DeferredToolRequests])

    @a.tool_plain(requires_approval=True)
    def apply_change(op: str) -> str:
        return d.apply(op)

    first = await a.run("proposal")
    assert len(first.output.approvals) == 1 and not d.events
    data = first.all_messages_json()
    d.mutate(case)
    for i in range(2 if case == "duplicate" else 1):
        history = ModelMessagesTypeAdapter.validate_json(data)
        await a.run(
            message_history=history,
            deferred_tool_results=DeferredToolResults(
                approvals={"call_1": case != "reject"}
            ),
        )


async def lg(d, case):
    def proposal(s):
        d.calls += 1
        return {"op": "ETH-4"}

    def wait(s):
        return {"ok": interrupt(s["op"])}

    def commit(s):
        return {"receipt": d.apply(s["op"]) if s["ok"] else "reject"}

    g = StateGraph(State)
    for f in [proposal, wait, commit]:
        g.add_node(f.__name__, f)
    for x, y in zip(
        [START, "proposal", "wait", "commit"], ["proposal", "wait", "commit", END]
    ):
        g.add_edge(x, y)
    cfg = {"configurable": {"thread_id": case}}
    with tempfile.TemporaryDirectory() as tmp:
        f = tmp + "/test.sqlite"
        with SqliteSaver.from_conn_string(f) as store:
            app = g.compile(checkpointer=store)
            res = app.invoke({"op": "start"}, cfg)
            assert res["__interrupt__"] and not d.events
            cp = app.get_state(cfg).config
        d.mutate(case)
        for i in range(2 if case == "duplicate" else 1):
            with SqliteSaver.from_conn_string(f) as store:
                app = g.compile(checkpointer=store)
                app.invoke(Command(resume=case != "reject"), cp)


async def main():
    for f in [lg, pa, oa]:
        for case in ["ok", "reject", "stale", "revoked", "duplicate"]:
            d = Domain()
            await f(d, case)
            print(
                f.__name__,
                case,
                "write attempts",
                d.probes,
                "applied",
                len(d.events),
                "stub steps",
                d.calls,
            )
            assert len(d.events) == int(case in ["ok", "duplicate"])
            assert (
                d.outcomes
                == {
                    "reject": [],
                    "stale": ["conflict"],
                    "revoked": ["denied"],
                    "duplicate": ["applied", "applied"],
                    "ok": ["applied"],
                }[case]
            )
            assert d.probes == ({"reject": 0, "duplicate": 2}.get(case, 1))


if __name__ == "__main__":
    asyncio.run(main())
