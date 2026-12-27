"""The 30-day comparison of an idea check: same method, fresh data, no paid sources."""

import asyncio
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from app.automation import sources
from app.conversation import reads
from app.experiments import ideas

IDEA = dict(
    title="Biotech vs Nasdaq",
    hypothesis="Biotech beat the Nasdaq last quarter",
    symbols=["XBI"],
    days=90,
    method="Total return of XBI over the window",
)
MAIN = dict(
    verdict="supported",
    summary="XBI rose over 90 days.",
    figures=[dict(label="XBI 90d", value="+89%")],
    period="Last 90 days",
    caveats=[],
)
RECENT = dict(
    verdict="refuted",
    summary="XBI rose less over 30 days.",
    figures=[dict(label="XBI 30d", value="+29%")],
    period="Last 30 days",
    caveats=["Short window"],
)
KEYS = {"period", "verdict", "summary", "figures", "caveats", "sources"}
PAID = {"web_search", "news_search", "x_posts", "search_trends", "fundamentals"}


def call(tool, **args):
    return ToolCallPart(tool, args)


def history(symbol, days, source):
    closes = [100.0 + i for i in range(days)]
    return dict(seriesName=symbol, closes=closes, source=f"fixture {days}d")


def computed(days, finding):
    return [
        call("price_history", symbol="XBI", days=days),
        call("analyze", code="round(XBI[-1] / XBI[0] - 1, 4)", series=["XBI"]),
        call("final_result", **finding),
    ]


def run(monkeypatch, main, recent, spec=IDEA, fetch=history):
    """Script the main pass and the 30-day pass separately; no provider calls."""
    seen = {"main": [], "recent": []}

    def respond(messages, info):
        name = "recent" if '"pass"' in messages[0].parts[-1].content else "main"
        steps = recent if name == "recent" else main
        seen[name].append((messages, {t.name for t in info.function_tools}))
        step = steps[min(len(seen[name]), len(steps)) - 1]
        if isinstance(step, Exception):
            raise step
        return ModelResponse(parts=[step])

    monkeypatch.setattr(ideas, "checker", lambda: ideas.build(FunctionModel(respond)))
    monkeypatch.setattr(reads.tools, "price_history", fetch)
    result, title, _ = ideas.run(dict(spec=spec, owner="u", session_id="s"))
    return result, title, seen


def returned(messages):
    return [
        p.content
        for m in messages
        for p in getattr(m, "parts", [])
        if isinstance(p, ToolReturnPart)
    ]


def test_recent_pass_reports_a_complete_finding_from_30_day_data(monkeypatch):
    # A 90-day read is refused, so the pass has to fetch the 30 days itself.
    recent = [call("price_history", symbol="XBI", days=90), *computed(30, RECENT)]
    result, title, seen = run(monkeypatch, computed(90, MAIN), recent)
    assert title == "Idea · Biotech vs Nasdaq · supported"
    assert {k: result[k] for k in MAIN} == MAIN and "recentError" not in result
    assert set(result["recent"]) == KEYS
    assert {k: result["recent"][k] for k in RECENT} == RECENT
    # Sources come from each pass alone.
    assert result["recent"]["sources"] == ["fixture 30d", "Monty sandbox"]
    assert result["sources"] == ["fixture 90d", "Monty sandbox"]
    # Paid tools are offered to the main pass but hidden from the 30-day pass.
    assert PAID <= seen["main"][0][1] and not PAID & seen["recent"][0][1]
    refused, _, change = returned(seen["recent"][-1][0])
    assert refused["error"] == "policy_blocked" and "90 days" in refused["detail"]
    assert change["result"] == round(129 / 100 - 1, 4)
    assert returned(seen["main"][-1][0])[-1]["result"] == round(189 / 100 - 1, 4)


def test_a_30_day_idea_reuses_its_own_finding(monkeypatch):
    result, _, seen = run(monkeypatch, computed(30, MAIN), [], IDEA | dict(days=30))
    assert result["recent"] == {k: result[k] for k in KEYS} and not seen["recent"]


def test_recent_figures_not_computed_from_30_day_data_are_not_stored(monkeypatch):
    # Copying the main finding without fetching and computing is rejected.
    result, _, _ = run(monkeypatch, computed(90, MAIN), [call("final_result", **MAIN)])
    assert "recent" not in result and result["verdict"] == "supported"
    assert result["recentError"] == "No figures were computed from 30-day data"

    # So is a pass whose 30-day data is missing, whatever its answer claims.
    def gap(symbol, days, source):
        if days == 30:
            raise reads.market_data.MissingData("No XBI bars in the last 30 days")
        return history(symbol, days, source)

    no_data = [
        call("price_history", symbol="XBI", days=30),
        call("final_result", **RECENT),
    ]
    result, _, seen = run(monkeypatch, computed(90, MAIN), no_data, fetch=gap)
    assert "recent" not in result and result["verdict"] == "supported"
    assert result["recentError"] == "No figures were computed from 30-day data"
    assert returned(seen["recent"][-1][0])[0]["error"] == "data_issue"


def test_recent_failure_or_no_time_keeps_the_main_report(monkeypatch):
    result, title, _ = run(monkeypatch, computed(90, MAIN), [RuntimeError("down")])
    assert result["recentError"] == "30-day check unavailable: RuntimeError"
    assert title.endswith("supported") and result["verdict"] == "supported"
    monkeypatch.setattr(ideas, "TOTAL_SECONDS", 10)
    result, _, seen = run(monkeypatch, computed(90, MAIN), computed(30, RECENT))
    assert result["recentError"] == "No time left in this check for the 30-day window"
    assert not seen["recent"] and result["verdict"] == "supported"


def test_windowed_reads_refuse_longer_history_and_paid_sources(monkeypatch):
    deps = reads.Deps("q", "u", "s", window=30, free_only=True)
    ctx = SimpleNamespace(deps=deps)
    monkeypatch.setattr(sources, "web_search", lambda q: pytest.fail("paid call"))
    for fn, kw in (
        (reads.price_history, dict(symbol="XBI", days=31)),
        (reads.price_history, dict(symbol="XBI", days=7)),
        (reads.candles, dict(coin="ETH", interval="1d", bars=31)),
        (reads.funding_history, dict(coin="ETH", hours=31 * 24)),
        (reads.crypto_sentiment, dict(days=90)),
    ):
        out = asyncio.run(fn(ctx, **kw))
        assert out["error"] == "policy_blocked" and "last 30 days" in out["detail"]
    assert asyncio.run(reads.web_search(ctx, "XBI")) == reads.FREE_ONLY
    assert deps.calls == 0 and deps.paid == 0 and not deps.reads


@pytest.mark.parametrize(
    "args",
    [
        dict(code="42", series=["XBI"]),
        dict(code="fake[-1]", data={"fake": [42.0]}),
    ],
)
def test_comparison_rejects_unrelated_arithmetic(monkeypatch, args):
    recent = [
        call("price_history", symbol="XBI", days=30),
        call("analyze", **args),
        call("final_result", **RECENT),
    ]
    result, _, _ = run(monkeypatch, computed(90, MAIN), recent)
    assert "recent" not in result and result["recentError"]
