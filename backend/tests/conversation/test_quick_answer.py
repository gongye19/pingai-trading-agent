"""Complete prefetched evidence answers without hidden reasoning, for that turn only."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart

from app.conversation import agent, evidence, reads

VALUE = "我觉得英伟达被高估了"
WORRY = "我很担心这个月的市场"


def sse(delta, finish=None):
    choice = dict(index=0, delta=delta, finish_reason=finish)
    chunk = dict(
        id="1",
        object="chat.completion.chunk",
        created=1,
        model="m",
        choices=[choice],
    )
    return "data: " + json.dumps(chunk) + "\n\n"


@pytest.fixture
def ask(monkeypatch):
    """Ask through the real GLM client; returns the request bodies it would send."""

    def run(
        question,
        status="ok",
        name="glm-5.4",
        ndjson=False,
        replies=("先看。",),
        url="https://glm.invalid/v4",
    ):
        sent = []

        def respond(request):
            sent.append(json.loads(request.content))
            text = replies[min(len(sent), len(replies)) - 1]
            if sent[-1].get("stream"):
                body = sse(dict(role="assistant", content=text)) + sse({}, "stop")
                return httpx.Response(
                    200,
                    text=body + "data: [DONE]\n\n",
                    headers={"content-type": "text/event-stream"},
                )
            message = dict(role="assistant", content=text)
            choice = dict(index=0, message=message, finish_reason="stop")
            return httpx.Response(
                200,
                json=dict(
                    id="1",
                    object="chat.completion",
                    created=1,
                    model=name,
                    choices=[choice],
                ),
            )

        async def events(ctx, stream):
            async for _ in stream:
                pass

        async def main():
            transport = httpx.MockTransport(respond)
            async with httpx.AsyncClient(transport=transport) as http:
                model = agent.glm(name, "fixture", url, http)
                built = agent.build(model, agent.settings(name))
                monkeypatch.setattr(agent, "assistant", lambda: built)
                for text in [question] if isinstance(question, str) else question:
                    await agent.ask(text, [], {}, events=events if ndjson else None)

        monkeypatch.setattr(
            evidence,
            "gather",
            lambda found, question, *args: dict(
                kind=found[0], status=status, items=[dict(source="Yahoo Finance")]
            ),
        )
        asyncio.run(main())
        return sent

    return run


def thinking(sent):
    return [body["thinking"]["type"] for body in sent]


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize(
    "question",
    [
        VALUE,
        WORRY,
        "特斯拉是不是太贵了",
        "I think Nvidia is overvalued",
        "I'm nervous about the stock market this month",
    ],
)
def test_complete_evidence_skips_reasoning_only(ask, question, ndjson):
    (body,) = ask(question, ndjson=ndjson)
    assert thinking([body]) == ["disabled"]
    kept = agent.settings("glm-5.4")
    assert body["temperature"] == kept["temperature"]
    assert kept["max_tokens"] in (
        body.get("max_tokens"),
        body.get("max_completion_tokens"),
    )
    assert body["tools"]


@pytest.mark.parametrize("status", ["partial", "unavailable"])
@pytest.mark.parametrize("question", [VALUE, WORRY])
def test_incomplete_evidence_keeps_reasoning(ask, question, status):
    assert thinking(ask(question, status)) == ["enabled"]


DEEP = "请深入研究英伟达是不是被高估了"


@pytest.mark.parametrize(
    "question",
    [
        DEEP,
        "对比同行，英伟达估值太高了吗",
        "英伟达被高估了，我的仓位怎么办",
        "我担心今年的市场",
        "为什么大家说英伟达被高估了",
        VALUE + "，" + "这是我的一些想法" * 20,
    ],
)
def test_deeper_or_trading_research_keeps_reasoning(ask, question):
    assert thinking(ask(question)) == ["enabled"]


@pytest.mark.parametrize(
    "question",
    [
        "你好",
        "Give me a detailed view on whether Nvidia is overvalued",
        "I'm worried about the market, should I sell",
    ],
)
def test_first_request_without_evidence_skips_reasoning(ask, question):
    # It only picks tools or answers briefly; requests after reads keep thinking.
    assert thinking(ask(question)) == ["disabled"]


def test_next_turn_thinks_again(ask):
    assert thinking(ask([VALUE, DEEP, WORRY])) == ["disabled", "enabled", "disabled"]


def test_answer_check_still_retries(ask):
    sent = ask(VALUE, replies=("回测卡片已创建。", "先看估值依据。"))
    assert thinking(sent) == ["disabled", "disabled"]


@pytest.mark.parametrize("name", ["glm-4.7", "glm-5.4-air"])
def test_other_models_get_no_override(ask, name):
    (body,) = ask(VALUE, name=name)
    assert body["thinking"] == agent.settings(name)["extra_body"]["thinking"]
    assert (
        agent.turn_settings(agent.Deps(VALUE, research={"status": "ok"}), name) is None
    )


def test_only_the_first_request_skips_thinking():
    read = SimpleNamespace(name=next(iter(reads.TOOLS.tools)))
    offered = SimpleNamespace(function_tools=[read])
    on = {"extra_body": {"thinking": {"type": "enabled"}}}
    first = [ModelRequest.user_text_prompt("ETH?")]
    later = first + [ModelResponse([TextPart("")]), ModelRequest.user_text_prompt("")]
    for messages, fast, wanted in [
        (first, True, "disabled"),
        (later, True, "enabled"),  # After reads, weighing them keeps thinking.
        (first, False, "enabled"),  # Evidence was prefetched for this turn.
    ]:
        settings = on | ({agent.FAST_FIRST: True} if fast else {})
        _, sent = agent.answer_only(messages, settings, offered)
        assert sent["extra_body"]["thinking"]["type"] == wanted
        assert agent.FAST_FIRST not in sent


@pytest.mark.parametrize("ndjson", [False, True])
@pytest.mark.parametrize("question", [VALUE, "什么是波动率？"])
def test_standard_54_quick_reply_never_disables_thinking(ask, ndjson, question):
    (body,) = ask(question, ndjson=ndjson, url="https://open.bigmodel.cn/api/paas/v4/")
    assert body["thinking"] == {"type": "enabled"}
    assert body["reasoning_effort"] == "low"
    assert agent.FAST_FIRST not in body
