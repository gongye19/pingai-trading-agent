"""An Idea has one selected window. No provider calls or exchange writes."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.conversation import agent, reads
from app.experiments import ideas
from app.market.market_data import Bar
from tests.support.models import call, feed, returns, scripted, use

IDEA = dict(
    title="Biotech",
    hypothesis="XBI rose",
    symbols=["XBI"],
    method="Total return of XBI over the selected window",
)


def test_missing_period_asks_before_starting_and_accepts_default(monkeypatch):
    started = []

    def start(owner, spec, session):
        started.append(spec)
        return {"kind": "idea", "id": "i"}, True

    monkeypatch.setattr(agent.work, "start_idea", start)
    monkeypatch.setattr(agent.work, "public", lambda row: row)
    question = "帮我验证生物科技板块有没有上涨"
    ask = "想验证多长时间？默认近 30 天，也可以指定其他时长。"
    idea = IDEA | {"days": 30}
    for quote in ("", "近 30 天", "生物科技"):
        seen = use(
            monkeypatch, call("validate_idea", idea=idea, window_quote=quote), ask
        )
        result = asyncio.run(agent.ask(question, [], owner="u", session="s"))
        assert returns(seen)[0]["error"] == "clarification_required"
        assert not result.actions and not started
    use(
        monkeypatch, call("validate_idea", idea=idea, window_quote="按默认"), "已开始。"
    )
    asyncio.run(agent.ask("按默认", [(question, ask)], owner="u", session="s"))
    assert started == [idea]


@pytest.mark.parametrize(
    "question,days,quote,allowed",
    [
        ("验证跌 5% 后持有 3 天", 3, "", False),
        ("验证跌 5% 后持有 3 天", 3, "3 天", False),
        ("hold for 3 days over the last 90 days", 3, "3 days", False),
        ("hold for 3 days over the last 90 days", 90, "", True),
        ("过去三个月验证跌 5% 后持有 3 天", 90, "过去三个月", True),
        ("改成 14 天", 30, "14 天", False),
        ("改成 14 天", 14, "14 天", True),
        ("过去三个月", 90, "三个月", True),
        ("use the default", 90, "default", False),
        ("use the default", 30, "default", True),
        ("last 45 days", 45, "", True),
        ("last 45 days", 30, "30 days", False),
    ],
)
def test_window_choice(question, days, quote, allowed):
    assert agent.chosen_window(reads.Deps(question), days, quote) is allowed


def test_correction_overrides_prior_choice():
    deps = reads.Deps("改成 14 天", prior_questions=("过去 90 天",))
    assert not agent.chosen_window(deps, 90, "过去 90 天")
    assert agent.chosen_window(deps, 14, "14 天")


@pytest.mark.parametrize("days", [1, 7, 14, 30, 90, 365, 1095])
def test_one_pass_uses_every_completed_day(monkeypatch, days):
    today = datetime.now(UTC).date()

    def bar(i):
        value = Decimal(1200 - i)
        return Bar(today - timedelta(days=i), value, value, value, value)

    bars = [bar(i) for i in range(1100, -1, -1)]
    monkeypatch.setattr(reads.market_data, "series", feed(bars))
    finding = dict(
        verdict="supported", summary="XBI rose.", figures=[], period=f"{days}d"
    )
    model, seen = scripted(
        call("price_history", symbol="XBI"),
        call("analyze", code="[len(XBI), XBI[0], XBI[-1]]", series=["XBI"]),
        call("final_result", **finding),
    )
    monkeypatch.setattr(ideas, "checker", lambda: ideas.build(model))
    result, title, _ = ideas.run(
        dict(spec=IDEA | {"days": days}, owner="u", session_id="s")
    )
    assert title == "Idea · Biotech · supported"
    assert len(seen) == 3 and json.loads(seen[0][0].parts[-1].content)["days"] == days
    assert returns(seen)[-1]["result"] == [days, 1200 - days, 1199]
    assert "recent" not in result and "recentError" not in result
    assert result["period"] == f"{days}d" and result["reads"] == 2


def test_windowed_reads_refuse_unrequested_history(monkeypatch):
    ctx = SimpleNamespace(deps=reads.Deps("q", "u", "s", window=14))
    for fn, kw in (
        (reads.price_history, dict(symbol="XBI", days=30)),
        (reads.price_history, dict(symbol="XBI", days=7)),
        (reads.candles, dict(coin="ETH", interval="1d", bars=15)),
        (reads.funding_history, dict(coin="ETH", hours=15 * 24)),
        (reads.crypto_sentiment, dict(days=90)),
    ):
        out = asyncio.run(fn(ctx, **kw))
        assert out["error"] == "policy_blocked" and "last 14 days" in out["detail"]
    assert ctx.deps.calls == 0 and not ctx.deps.reads


def test_missing_data_does_not_fall_back_to_thirty_days(monkeypatch):
    monkeypatch.setattr(reads.market_data, "series", feed([]))
    ctx = SimpleNamespace(deps=reads.Deps("q", window=90))
    result = asyncio.run(reads.price_history(ctx, "XBI"))
    assert result["error"] == "data_issue" and "90 days" in result["detail"]
    assert not ctx.deps.series and ctx.deps.calls == 1


def test_unrelated_calculation_cannot_claim_to_use_window_prices():
    ctx = SimpleNamespace(deps=reads.Deps("q", window=90, series={"XBI": [100, 110]}))
    result = asyncio.run(reads.analyze(ctx, "42", series=["XBI"]))
    assert "error" in result


@pytest.mark.parametrize(
    "question,days,quote,allowed",
    [
        ("验证XBI过去90天的涨幅，改成14天", 90, "过去90天", False),
        ("验证XBI过去90天的涨幅，改成14天", 14, "14天", True),
        ("改为近两周", 90, "过去90天", False),
        ("改为近两周", 90, "两周", False),
        ("改为近两周", 14, "两周", True),
        ("先别用默认，等我确认", 30, "默认", False),
        ("不要用默认的30天，改为过去两周", 14, "两周", True),
        ("等我确认", 90, "过去90天", False),
        ("Don't use the default yet", 30, "default", False),
        ("Use 90 days, change it to 2 weeks", 90, "90 days", False),
        ("Use 90 days, change it to 2 weeks", 14, "2 weeks", True),
        ("把 90 天改成 7 天", 90, "", False),
        ("比较XBI近30天还是90天好？", 30, "近30天", False),
        ("先不验证", 30, "先不验证", False),
        ("先确认口径", 90, "过去90天", False),
        ("90天合适吗？", 90, "90天", False),
        ("今天想验证科技行情", 30, "今天", False),
        ("验证持有期为3天的收益", 3, "3天", False),
        ("Verify a holding period of 3 days", 3, "3 days", False),
        ("今天想验证过去三个月，持有期为3天", 90, "三个月", True),
    ],
)
def test_replacement_and_withdrawal_override_the_tool(question, days, quote, allowed):
    deps = reads.Deps(question, prior_questions=("验证过去90天",))
    assert agent.chosen_window(deps, days, quote) is allowed
