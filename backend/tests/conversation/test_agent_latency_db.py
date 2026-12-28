"""Time the actual chat API up to its first ASGI text chunk, not a buffered client.

From backend, use PINGAI_TEST_DB=1 PINGAI_SAMPLES=9 uv run --locked pytest -s
tests/conversation/test_agent_latency_db.py. Public reads wait 30 ms each.
GLM responses are scripted SSE. This measures host costs, not model quality.
"""

import json
import os
import time
from statistics import median

import httpx2
import pytest

from app.conversation import agent, streaming
from app.market import hyperliquid, markets
from app.market.markets import directory
from tests.support.http import stream


@pytest.mark.parametrize(
    "calls", [(), ("quote", "market_snapshot"), ("quote", "quote")]
)
def test_scripted_chat_latency(clients, monkeypatch, calls):
    client, _ = clients
    first, sizes, reads = [], [], []
    original = streaming.StreamingResponse.stream_response

    async def response(self, send):
        async def record(event):
            if event.get("body") and json.loads(event["body"])["type"] == "delta":
                first.append(time.perf_counter())
            await send(event)

        await original(self, record)

    def info(name, **params):
        reads.append(name)
        time.sleep(0.030)
        meta = {"universe": [{"name": "ETH", "szDecimals": 4}]}
        return {
            "allPerpMetas": [meta],
            "spotMeta": {"tokens": [], "universe": []},
            "allMids": {"ETH": "2000"},
            "l2Book": {"levels": [[{"px": "1999"}], [{"px": "2001"}]]},
            "metaAndAssetCtxs": [meta, [{"markPx": "2000", "oraclePx": "1999"}]],
        }[name]

    def glm(request):
        sizes.append(len(request.content))
        body = json.loads(request.content)
        # The first request only picks tools; requests after reads keep thinking.
        assert body["thinking"]["type"] == ("disabled" if not sizes[1:] else "enabled")
        tools = [
            {
                "index": i,
                "id": f"q{i}",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(
                        {"symbol" if name == "quote" else "coin": "ETH"}
                    ),
                },
            }
            for i, name in enumerate(calls)
        ]
        asking = tools and len(sizes) == 1
        delta = (
            {"tool_calls": tools}
            if asking
            else {"content": "2000" if calls else "Which period?"}
        )
        if not asking:
            replies = [
                json.loads(m["content"])
                for m in body["messages"]
                if m["role"] == "tool"
            ]
            assert len(replies) == len(calls)
            assert all((r.get("price") or r.get("markPx")) == "2000" for r in replies)
        chunk = dict(
            id="mock",
            created=1,
            object="chat.completion.chunk",
            model="glm-5.4",
            choices=[
                dict(
                    index=0,
                    delta=dict(role="assistant", **delta),
                    finish_reason="tool_calls" if asking else "stop",
                )
            ],
        )
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n",
        )

    transport = httpx2.AsyncClient(transport=httpx2.MockTransport(glm))
    provider = agent.glm("glm-5.4", "fixture", "https://model.invalid", transport)
    built = agent.build(provider, agent.settings("glm-5.4"))
    monkeypatch.setattr(agent, "config", lambda: ("glm-5.4", "fixture", ""))
    monkeypatch.setattr(agent, "assistant", lambda: built)
    monkeypatch.setattr(streaming.StreamingResponse, "stream_response", response)
    monkeypatch.setattr(hyperliquid, "info", info)
    monkeypatch.setattr(markets, "directory", directory)
    samples = []
    for _ in range(int(os.getenv("PINGAI_SAMPLES", "1")) + 1):
        monkeypatch.setattr(markets, "_cache", {})
        first.clear()
        sizes.clear()
        reads.clear()
        start = time.perf_counter()
        events = stream(
            client,
            "chat",
            session_id="s",
            question="ETH?" if calls else "Biotech will grow",
        )
        end = time.perf_counter()
        assert events[-1]["type"] == "done", events
        reply = events[-1]["reply"]
        assert reply["answer"] == ("2000" if calls else "Which period?")
        assert bool(reply["sources"]) == bool(calls)
        assert reads.count("allMids") == int("quote" in calls)
        assert not reply["approval"] and not reply["actions"]
        assert len(first) == 1 and len(sizes) == 1 + bool(calls)
        samples.append(((first[0] - start) * 1000, (end - start) * 1000))
    print(
        calls,
        "first text / total ms",
        [round(median(s), 1) for s in zip(*samples[1:], strict=True)],
        "input bytes per round",
        sizes,
        "market reads",
        len(reads),
    )
