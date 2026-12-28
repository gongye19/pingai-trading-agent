"""Prefetched evidence is not contradicted by an older "no tools, no view" rule."""

from app.conversation import agent


def test_prefetched_evidence_is_answered_without_more_tools():
    text = " ".join(agent.PROMPT.split())
    assert "respond directly without tools" not in text
    assert "or run research yet" not in text
    assert (
        "context.research is present, it was fetched for this message: write the "
        "answer from it without calling more tools, searches or paid sources"
    ) in text
    assert "explicitly ask for research or verification, use the relevant tools" in text


def test_simple_view_first_answer_is_short_and_sourced():
    text = " ".join(agent.PROMPT.split())
    for part in (
        "about 160-240 Chinese characters or 100-150 English words",
        "the two or three key facts with their source and date",
        "one counterpoint or gap, then at most one focused question",
        "No repeated disclaimers, generic option lists, or remarks on Hyperliquid "
        "listing unless asked",
        "When the evidence is missing, say what is unknown instead of judging",
        "A longer or explicit research question is not limited this way",
    ):
        assert part in text


def test_newcomer_answer_is_short_and_states_what_needs_approval():
    text = " ".join(agent.PROMPT.split())
    for part in (
        "about 100-150 English words or 200-300 Chinese characters",
        "Research and quotes use free sources first and need no wallet or approval",
        "Both use history only, never Testnet or paper trading",
        "Signals (price alerts and scheduled research) start at once, with no approval",
        "A Testnet trade needs approval each time. A Tracking order alert or a "
        "published strategy needs one approval when set up, then runs on Testnet by "
        "itself",
    ):
        assert part in text


def test_only_the_research_host_hears_that_orders_are_off(monkeypatch):
    import asyncio

    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    got = []

    def respond(messages, info):
        got.append(messages[-1].instructions or "")
        return ModelResponse(parts=[TextPart("OK")])

    model = agent.Writer(FunctionModel(respond))
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model, {}))
    asyncio.run(agent.ask("What can you do?", [], owner="u", session="s"))
    assert agent.RESEARCH_HOST.strip() not in got[-1]
    monkeypatch.setattr(agent.public_access, "research_only", lambda: True)
    asyncio.run(agent.ask("What can you do?", [], owner="u", session="s"))
    assert agent.RESEARCH_HOST.strip() in got[-1]
