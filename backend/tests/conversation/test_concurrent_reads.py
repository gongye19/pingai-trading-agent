"""Avoid duplicate provider charges while preserving per-run isolation."""

import asyncio
from types import SimpleNamespace

from app.conversation import reads


def test_concurrent_paid_reads_share_one_attempt_and_retry_after_failure():
    ctx = SimpleNamespace(deps=reads.Deps("q", budget=2))
    attempts = []

    def paid(query):
        attempts.append(query)
        if len(attempts) == 1:
            raise TimeoutError
        return {"answer": "ok"}

    async def pair():
        return await asyncio.gather(
            *(reads.read(ctx, paid, "q", paid=True) for _ in range(2))
        )

    a, b = asyncio.run(pair())
    assert a == b and a["error"] == "unavailable"
    assert not ctx.deps.reads and not ctx.deps.pending
    assert asyncio.run(pair()) == [{"answer": "ok"}] * 2
    assert ctx.deps.calls == ctx.deps.paid == len(attempts) == 2
    assert ctx.deps.reads == [{"answer": "ok"}] and not ctx.deps.pending


def test_different_runs_and_same_named_tools_do_not_share_reads():
    a, b = (SimpleNamespace(deps=reads.Deps("q", u)) for u in ("a", "b"))
    calls = []

    def tool(name):
        def fetch():
            calls.append(name)
            return {"source": name}

        return fetch

    first, second = tool("first"), tool("second")

    async def run():
        return await asyncio.gather(
            reads.read(a, first), reads.read(b, first), reads.read(a, second)
        )

    assert [r["source"] for r in asyncio.run(run())] == ["first", "first", "second"]
    assert len(calls) == 3
    assert len(a.deps.reads) == 2 and len(b.deps.reads) == 1
