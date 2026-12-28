"""Searches: nothing found is done with count 0, a source that is down fails, a slow
search is not offered when no time is left for it, and news falls back to free."""

import asyncio
import time
from types import SimpleNamespace

import httpx
import pytest
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ToolCallPart,
    ToolReturnPart,
)

from app.automation import sources
from app.conversation import agent, reads, streaming
from app.errors import Unavailable
from app.market import market_data, markets


def step(tool, content, args=None):
    out = []
    steps = streaming.Steps(out.append)
    steps(FunctionToolCallEvent(ToolCallPart(tool, args or {"query": "x"}, "c1")))
    steps(FunctionToolResultEvent(ToolReturnPart(tool, content, "c1")))
    return out[-1]


def run(tool, deps, *args):
    return asyncio.run(getattr(reads, tool)(SimpleNamespace(deps=deps), *args))


def test_no_hyperliquid_market_is_done_with_count_zero(monkeypatch):
    rows = [dict(coin="BTC", base="BTC", kind="perp", dex="main", delisted=False)]
    monkeypatch.setattr(markets, "directory", lambda: rows)
    found = run("find_market", reads.Deps("q"), "ANT")
    assert found["matches"] == [] and "no live market for ANT" in found["note"]
    line = step("find_market", found)
    assert line["status"] == "done" and line["detail"] == {"count": 0}


def test_an_unreachable_market_directory_still_fails(monkeypatch):
    def down(kind, **params):
        raise httpx.ConnectError("private upstream detail")

    monkeypatch.setattr(markets.hyperliquid, "info", down)
    # conftest stubs the directory; load it through the real venue call instead.
    monkeypatch.setattr(markets, "directory", lambda: markets.call("allPerpMetas"))
    line = step("find_market", run("find_market", reads.Deps("q"), "GOOGL"))
    assert line["status"] == "failed" and line["reason"] == "unavailable"


def test_ticker_search_separates_no_match_from_an_outage(monkeypatch):
    class Empty:
        def raise_for_status(self):
            pass

        def json(self):
            return {"quotes": []}

    monkeypatch.setattr(market_data.httpx, "get", lambda *a, **k: Empty())
    line = step("search_symbols", run("search_symbols", reads.Deps("q"), "Anthropic"))
    # The search names its source; no Alpha Vantage here, so no fallback reason.
    assert line["status"] == "done"
    assert line["detail"] == {"count": 0, "venue": "yahoo"}

    def down(*args, **kwargs):
        raise httpx.ConnectError("private upstream detail")

    monkeypatch.setattr(market_data.httpx, "get", down)
    with pytest.raises(Unavailable):
        market_data.search("Anthropic")
    line = step("search_symbols", run("search_symbols", reads.Deps("q2"), "x"))
    assert line["status"] == "failed" and line["reason"] == "unavailable"


def offered(seconds_in, name):
    deps = reads.Deps("q", started=time.monotonic() - seconds_in)
    return reads.available(SimpleNamespace(deps=deps), SimpleNamespace(name=name))


def test_slow_searches_are_withdrawn_before_the_limit_but_analyze_stays():
    # 3100: analysis ended at 33 s, then GLM asked for news at 52 s, past 45 s.
    soft, room = reads.SOFT_SECONDS, reads.HEADROOM
    assert offered(soft - room - 5, "news") and offered(soft - room - 5, "analyze")
    assert not offered(soft - room + 5, "news")
    assert not offered(soft - room + 5, "price_history")
    assert offered(soft - room + 5, "analyze")
    assert not offered(soft + 1, "analyze")
    # The budget itself is unchanged: a read already asked for still runs to 45 s.
    assert not reads.spent(reads.Deps("q", started=time.monotonic() - soft + 5))


@pytest.fixture
def news(monkeypatch):
    calls = []

    def headlines(query, source):
        calls.append(("free", query))
        return {"source": source, "results": [{"title": "Free headline"}]}

    monkeypatch.setattr(sources, "headlines", headlines)
    return calls


def test_news_without_paid_search_uses_free_headlines_and_says_so(monkeypatch, news):
    monkeypatch.setattr(sources, "treg_credentials", lambda: None)

    def paid(query):
        raise AssertionError("paid search must not be tried")

    monkeypatch.setattr(sources, "news_search", paid)
    deps = reads.Deps("q")
    found = run("news_search", deps, "Anthropic valuation")
    assert found["results"] == [{"title": "Free headline"}]
    assert found["source"] == (
        "Yahoo Finance · free headlines (paid news search unavailable)"
    )
    assert deps.paid == 0 and news == [("free", "Anthropic valuation")]
    assert step("news_search", found)["status"] == "done"


@pytest.mark.parametrize("spent_paid,why", [(False, "unavailable"), (True, "used up")])
def test_failed_or_used_up_paid_news_falls_back_once(
    monkeypatch, news, spent_paid, why
):
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "token", None))
    tried = []

    def paid(query):
        tried.append(query)
        raise Unavailable("treg news search failed with HTTP 502")

    monkeypatch.setattr(sources, "news_search", paid)
    deps = reads.Deps("q", paid=reads.PAID_BUDGET if spent_paid else 0)
    found = run("news_search", deps, "Anthropic")
    assert found["source"].endswith(f"(paid news search {why})")
    assert tried == ([] if spent_paid else ["Anthropic"]) and len(news) == 1


def test_paid_news_that_works_is_returned_unchanged(monkeypatch, news):
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "token", None))
    answer = {"source": "treg · news search · free", "results": [{"title": "Paid"}]}
    monkeypatch.setattr(sources, "news_search", lambda query: answer)
    assert run("news_search", reads.Deps("q"), "Anthropic") == answer and not news


def test_news_after_the_time_budget_is_budget_not_a_fallback(monkeypatch, news):
    monkeypatch.setattr(sources, "treg_credentials", lambda: None)
    found = run("news_search", reads.Deps("q", soft=0), "Anthropic")
    assert step("news_search", found)["reason"] == "budget" and not news


def test_research_prompt_keeps_market_lookups_to_market_questions():
    assert "valuation question never needs find_market" in agent.PROMPT
    described = " ".join(reads.TOOLS.tools["find_market"].description.split())
    assert "company research and valuation never need it" in described
