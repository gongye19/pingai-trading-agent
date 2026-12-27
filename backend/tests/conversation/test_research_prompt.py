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
