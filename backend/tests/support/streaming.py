import json

from pydantic_ai.models.function import (
    DeltaToolCall,
    FunctionModel,
)

from app.conversation import agent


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


def step(number, action, status):
    return {"type": "progress", "step": number, "action": action, "status": status}
