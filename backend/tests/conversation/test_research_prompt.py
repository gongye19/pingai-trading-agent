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
