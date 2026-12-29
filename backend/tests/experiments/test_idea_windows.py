"""An idea check reads exactly its window. No provider calls or exchange writes.

Which window the user chose is decided by the task reading (test_task_state)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.conversation import idea_window, reads
from app.experiments import ideas
from app.market.market_data import Bar
from tests.support.models import call, feed, returns, scripted

IDEA = dict(
    title="Biotech",
    hypothesis="XBI rose",
    symbols=["XBI"],
    method="Total return of XBI over the selected window",
)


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
    ("text", "days"),
    [
        (
            "Validate an idea over the past 90 days: did Nvidia outperform the "
            "Nasdaq 100? Compare the cumulative returns of NVDA and QQQ over the "
            "same dates.",
            {90},
        ),
        (
            "over the past 365 days. Buy $100 when a daily close is above its 20-day "
            "simple moving average. Enter next open, hold for 5 sessions and exit at "
            "the next open.",
            {365},
        ),
        ("close above the 50-day exponential moving average over 2 years", {730}),
        ("Backtest NVDA over a 90-day window", {90}),
        ("the trend over 30d", {30}),
        ("a day", {1}),
        ("ten days", {10}),
        ("tend and attend", set()),
        (
            "用 Yahoo Finance 的 BTC-USD 做日线回测，最近180天，每当收盘价比前一天涨3%"
            "以上，下一天开盘买15美元，持有一天卖出，初始本金1000美元。只回测。",
            {180},
        ),
        ("第二天开盘买入，回看90天", {90}),
        ("买入之后一天卖出，过去一年", {365}),
        ("最后30天", {30}),
        ("最近1天", {1}),
    ],
)
def test_words_and_indicator_periods_are_not_lookbacks(text, days):
    # "and" is not "an d", "tend" is not "ten d", and an indicator's own period,
    # even with describing words before its name, is not the window.
    assert idea_window.intervals(text) == days


RECAP = (
    "确认这样回测吗：GOOGL 收盘价较 10 日均价（包含当日收盘价）"
    "下跌 3% 时买入 100 美元，"
    "回测过去 90 天，每笔持有 90 个交易日到期末不卖出，初始资金 10000 美元？"
)
