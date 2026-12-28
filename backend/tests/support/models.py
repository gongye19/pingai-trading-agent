import json
from datetime import date, timedelta
from decimal import Decimal

from pydantic_ai.messages import (
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from app.contracts import Plan
from app.conversation import agent
from app.errors import Invalid
from app.market.market_data import Bar, Series


def plan(**kw):
    fields = dict(
        name="GOOGL test",
        symbol="GOOGL",
        mode="dsl",
        condition="Down 3%",
        basis="Previous close",
        pct=3,
        direction="drops",
        days=45,
        hold=2,
        amount=100,
        capital=1000,
    )
    return Plan(**(fields | kw))


def python_plan(code="return len(closes)>1 and closes[-1]*100<=closes[-2]*97"):
    return plan(
        mode="python",
        code="def signal(closes):\n    " + code,
        checks=[
            dict(closes=[100, 97], expected=True),
            dict(closes=[100, 98], expected=False),
        ],
    )


def feed(data, daily=True):
    """A market_data.series stand-in returning fixed bars."""
    return lambda symbol, source="yahoo", missing="fail": Series(
        symbol, "fixture", "UTC", daily, data() if callable(data) else data, []
    )


def bars():
    def bar(i):
        price = Decimal({120: 97, 121: 95, 123: 105, 159: 95}.get(i, 100))
        return Bar(date(2025, 1, 1) + timedelta(days=i), price, price, price, price)

    return [bar(i) for i in range(160)]


class Seen(list):
    """Messages per model request, plus the tool names offered at each request."""

    def __init__(self):
        super().__init__()
        self.offered = []


def scripted(*replies):
    """A stand-in model: tool calls first, then the text answer. No provider calls.

    A list step sends several tool calls in one response, as parallel calls do."""
    seen = Seen()

    def respond(messages, info):
        seen.append(messages)
        seen.offered.append({t.name for t in info.function_tools})
        step = replies[min(len(seen), len(replies)) - 1]
        if isinstance(step, list):
            return ModelResponse(parts=step)
        if isinstance(step, ToolCallPart):
            return ModelResponse(parts=[step])
        return ModelResponse(parts=[TextPart(step)])

    async def stream(messages, info):
        """The same script for a streamed request."""
        for n, part in enumerate(respond(messages, info).parts):
            if isinstance(part, TextPart):
                yield part.content
            else:
                ids = dict(tool_call_id=part.tool_call_id)
                yield {n: DeltaToolCall(part.tool_name, json.dumps(part.args), **ids)}

    return FunctionModel(respond, stream_function=stream), seen


def call(tool, **args):
    return ToolCallPart(tool, json.loads(json.dumps(args, default=str)))


def returns(seen):
    """What the tools gave back to the model in the last request."""
    return [
        p.content
        for m in seen[-1]
        for p in getattr(m, "parts", [])
        if isinstance(p, ToolReturnPart)
    ]


def use(monkeypatch, *replies):
    model, seen = scripted(*replies)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model))
    return seen


class Runs:
    """In-memory paused runs with the same once-only claim as the database."""

    def __init__(self):
        self.rows = {}

    def save(self, owner, session, question, messages, pending, carry):
        key = f"run-{len(self.rows)}"
        self.rows[key] = dict(
            owner=owner,
            session_id=session,
            question=question,
            messages=json.loads(messages),
            pending=pending,
            carry=carry,
            state="waiting",
        )
        return key

    def claim(self, owner, key):
        row = self.rows[key]
        if row["owner"] != owner or row["state"] != "waiting":
            raise agent.approvals.Conflict("Already decided")
        row["state"] = "resumed"
        return row


def trading(monkeypatch):
    runs, sent, declined = Runs(), [], []
    monkeypatch.setattr(agent.approvals, "save", runs.save)
    monkeypatch.setattr(agent.approvals, "claim", runs.claim)

    def dispatch(owner, action, session, background=False):
        if action.kind == "task":
            raise Invalid("X access is not configured")
        kind = "alert" if action.kind == "alert" else "trade"
        return {"id": f"{kind}-1", "kind": kind, "state": "review"}

    monkeypatch.setattr(agent.tools, "dispatch", dispatch)
    monkeypatch.setattr(
        agent.orders,
        "process",
        lambda owner, key, confirm: (
            sent.append(key)
            or {"state": "filled", "result": {"avgPx": "2000"}, "spec": {}}
        ),
    )
    monkeypatch.setattr(agent.orders, "decline", lambda o, k: declined.append(k))
    return runs, sent, declined
