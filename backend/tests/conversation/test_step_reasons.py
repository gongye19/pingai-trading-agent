"""A failed step says why in one word, so the client can tell a spent budget, a bad
call, a down service, flawed data and the paid limit apart without the error text."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ToolCallPart,
    ToolReturnPart,
)

from app.conversation import reads, streaming
from app.errors import DataIssue, Unavailable, VenueUnsupported

PRIVATE = "provider said something private about anthropic"


def ended(content=None, outcome="success"):
    out = []
    steps = streaming.Steps(out.append)
    steps(FunctionToolCallEvent(ToolCallPart("news", {"query": "x"}, "c1")))
    part = ToolReturnPart("news", content, "c1", outcome=outcome)
    steps(FunctionToolResultEvent(part))
    (line,) = out[1:]
    assert PRIVATE not in json.dumps(line)
    return line


@pytest.mark.parametrize(
    "content,expected",
    [
        (reads.BUDGET, "budget"),
        (reads.PAID, "limited"),
        (reads.failure(Unavailable(PRIVATE)), "unavailable"),
        (reads.failure(RuntimeError(PRIVATE)), "unavailable"),
        (reads.failure(DataIssue(PRIVATE)), "data_issue"),
        (reads.failure(VenueUnsupported(PRIVATE)), "invalid"),
        ({"error": "invalid", "detail": PRIVATE}, "invalid"),
        ({"error": "clarification_required", "detail": PRIVATE}, "invalid"),
        (
            {"error": "policy_blocked", "reason": "budget", "detail": "One per reply"},
            "budget",
        ),
        # An unknown reason word is never passed through.
        ({"error": "unavailable", "reason": PRIVATE}, "unavailable"),
    ],
)
def test_each_error_kind_has_one_reason(content, expected):
    line = ended(content)
    assert line["status"] == "failed" and line["reason"] == expected
    assert line["reason"] in streaming.REASONS and "detail" not in line


@pytest.mark.parametrize(
    "outcome,expected",
    # Retried: the arguments failed validation.
    [("retried", "invalid"), ("failed", "unavailable"), ("interrupted", "budget")],
)
def test_framework_outcomes_have_a_reason(outcome, expected):
    assert ended(PRIVATE, outcome)["reason"] == expected


def test_a_done_step_has_no_reason():
    line = ended({"results": [], "source": "fixture"})
    assert line["status"] == "done" and "reason" not in line


def test_calls_left_open_were_cut_by_the_budget_or_by_an_error():
    for interrupted, expected in ((False, "budget"), (True, "unavailable")):
        out = []
        steps = streaming.Steps(out.append)
        steps(FunctionToolCallEvent(ToolCallPart("analyze", {"code": "1"}, "c1")))
        steps.finish(interrupted=interrupted)
        assert out[-1] == {
            "step": 1,
            "action": "compute",
            "status": "failed",
            "reason": expected,
        }


def test_spent_time_and_paid_limits_reach_the_step(monkeypatch):
    monkeypatch.setattr(reads.sources, "news_search", lambda query: {"results": []})
    late = reads.Deps("q", soft=0)
    ctx = SimpleNamespace(deps=late)
    assert ended(asyncio.run(reads.news_search(ctx, "a")))["reason"] == "budget"
    paid = reads.Deps("q", paid=reads.PAID_BUDGET)
    ctx = SimpleNamespace(deps=paid)
    assert ended(asyncio.run(reads.news_search(ctx, "b")))["reason"] == "limited"
