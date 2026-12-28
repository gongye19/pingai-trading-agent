"""Optional Alpha Vantage research on fixed replies. No network, no real key."""

import asyncio
import logging
from collections import deque
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from app.automation import alpha_vantage as av
from app.automation import sources
from app.automation.alpha_vantage import local_env as read_backend_env
from app.conversation import agent, reads
from app.database import ROOT
from app.errors import DataIssue, NotFound, Unavailable
from app.market import markets

KEY = "TESTKEY0123456789"
OVERVIEW = {
    "Symbol": "NVDA",
    "Name": "NVIDIA Corporation",
    "Exchange": "NASDAQ",
    "Currency": "USD",
    "Sector": "TECHNOLOGY",
    "LatestQuarter": "2026-10-31",
    "MarketCapitalization": "4500000000000",
    "PERatio": "52.1",
    "ForwardPE": "None",
    "ProfitMargin": "0.55",
    "AnalystTargetPrice": "210.5",
    "Description": "Long text the agent does not need.",
}
EARNINGS = {
    "symbol": "NVDA",
    "quarterlyEarnings": [
        {
            "fiscalDateEnding": f"2026-{m:02d}-28",
            "reportedDate": f"2026-{m:02d}-20",
            "reportedEPS": "1.05",
            "estimatedEPS": "1.00",
            "surprisePercentage": "5",
        }
        for m in (10, 7, 4, 1, 1)
    ],
}


def article(title, url="https://news.example/a", when="20261227T153000", **mine):
    scores = {
        "ticker": "NVDA",
        "relevance_score": "0.8",
        "ticker_sentiment_score": "0.3",
        "ticker_sentiment_label": "Somewhat-Bullish",
    } | mine
    return {
        "title": title,
        "url": url,
        "time_published": when,
        "source": "Example Wire",
        "summary": "s" * 500,
        "ticker_sentiment": [scores],
    }


NEWS = {
    "feed": [
        article("Kept"),
        article("Script link", url="javascript:alert(1)"),
        article("No host", url="https:///x"),
        article("Bad date", when="soon"),
        article("Other ticker", ticker="AMD"),
        article(f"Echo apikey=TESTKEY0123456789 and {KEY}"),
    ]
}


@pytest.fixture
def alpha(monkeypatch):
    """A configured key and fixed replies per function; records each request."""
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    monkeypatch.setattr(markets, "_cache", {})
    monkeypatch.setattr(av, "_calls", deque())
    monkeypatch.setattr(av, "_day", [None, 0])
    monkeypatch.setattr(av, "_paused", [0.0, "limit"])
    monkeypatch.setattr(av, "_premium", {})
    replies = {"OVERVIEW": OVERVIEW, "EARNINGS": EARNINGS, "NEWS_SENTIMENT": NEWS}
    seen = []

    def get(url, params, timeout, follow_redirects):
        seen.append(params)
        assert url == av.URL and timeout is av.TIMEOUT and not follow_redirects
        reply = replies[params["function"]]
        if isinstance(reply, Exception):
            raise reply
        status, body = reply if isinstance(reply, tuple) else (200, reply)
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(av.httpx, "get", get)
    return SimpleNamespace(replies=replies, seen=seen)


def test_key_comes_from_env_or_backend_env_and_never_on_public_hosts(monkeypatch):
    assert not av.configured()
    monkeypatch.setattr(av, "local_env", lambda: {"ALPHA_VANTAGE_API_KEY": " k1 "})
    assert av.api_key() == "k1"
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "k2")
    assert av.api_key() == "k2"
    for name in ("PINGAI_PUBLIC_ORIGIN", "RAILWAY_ENVIRONMENT"):
        monkeypatch.setenv(name, "x")
        assert av.api_key() is None
        monkeypatch.delenv(name)
    read = []
    monkeypatch.setattr(av, "dotenv_values", lambda *a, **k: read.append((a, k)) or {})
    assert read_backend_env() == {}
    assert read == [((ROOT / ".env",), {"interpolate": False})]


def test_fundamentals_join_overview_and_four_quarters_with_dates(alpha):
    out = av.fundamentals(" nvda ")
    assert out["source"] == "Alpha Vantage · OVERVIEW, EARNINGS"
    assert out["symbol"] == "NVDA" and "missing" not in out
    assert out["profile"]["name"] == "NVIDIA Corporation"
    assert out["profile"]["latestQuarter"] == "2026-10-31"
    assert out["metrics"] == {
        "marketCapitalization": "4500000000000",
        "peRatio": "52.1",
        "profitMargin": "0.55",
        "analystTargetPrice": "210.5",
    }
    assert [q["reportedDate"] for q in out["quarterlyEarnings"]] == [
        "2026-10-20",
        "2026-07-20",
        "2026-04-20",
        "2026-01-20",
    ]
    assert set(out["fetchedAt"]) == {"OVERVIEW", "EARNINGS"}
    assert [p["function"] for p in alpha.seen] == ["OVERVIEW", "EARNINGS"]
    assert all(p["apikey"] == KEY and p["symbol"] == "NVDA" for p in alpha.seen)
    assert KEY not in str(out)
    # Cached: a repeat asks nothing.
    assert av.fundamentals("NVDA") == out and len(alpha.seen) == 2


def test_one_part_answering_is_returned_and_a_limit_reply_pauses_calls(alpha):
    alpha.replies["EARNINGS"] = {
        "Information": "Our standard API rate limit is 25 requests per day. "
        "Please subscribe to any of our premium plans."
    }
    out = av.fundamentals("NVDA")
    assert (
        out["source"] == "Alpha Vantage · OVERVIEW" and "quarterlyEarnings" not in out
    )
    assert out["missing"] == ["EARNINGS: Alpha Vantage rate limit reached."]
    with pytest.raises(Unavailable, match="paused"):
        av.news("NVDA")
    assert len(alpha.seen) == 2


@pytest.mark.parametrize(
    ("function", "reply"),
    [
        ("OVERVIEW", OVERVIEW | {"Symbol": "NVDS"}),
        ("EARNINGS", EARNINGS | {"symbol": "AMD"}),
    ],
)
def test_a_reply_about_another_company_is_refused(alpha, function, reply):
    alpha.replies[function] = reply
    out = av.fundamentals("NVDA")
    (gap,) = out["missing"]
    assert gap.startswith(function) and "another symbol" in gap


def test_both_parts_failing_raises_with_both_gaps(alpha):
    alpha.replies["OVERVIEW"] = OVERVIEW | {"Symbol": "NVDS"}
    alpha.replies["EARNINGS"] = EARNINGS | {"symbol": "AMD"}
    with pytest.raises(DataIssue) as found:
        av.fundamentals("NVDA")
    assert "OVERVIEW:" in found.value.detail and "EARNINGS:" in found.value.detail


def test_news_keeps_this_tickers_scores_with_valid_links_and_dates(alpha):
    out = av.news("NVDA")
    assert out["source"] == "Alpha Vantage · NEWS_SENTIMENT" and out["symbol"] == "NVDA"
    assert [r["title"] for r in out["results"]] == [
        "Kept",
        "Echo apikey=[hidden] and [hidden]",
    ]
    kept = out["results"][0]
    assert kept["published"] == "2026-12-27T15:30:00" and len(kept["summary"]) == 300
    assert (kept["relevance"], kept["sentiment"]) == ("0.8", "0.3")
    assert kept["sentimentLabel"] == "Somewhat-Bullish"
    assert "time zone" in out["notes"] and KEY not in str(out)
    params = alpha.seen[0]
    assert params["tickers"] == "NVDA" and params["sort"] == "LATEST"


def test_cached_answers_need_the_key_still_present(alpha, monkeypatch):
    av.fundamentals("NVDA")
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY")
    with pytest.raises(Unavailable, match="not configured"):
        av.fundamentals("NVDA")
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    monkeypatch.setenv("PINGAI_PUBLIC_ORIGIN", "https://web.example.com")
    with pytest.raises(Unavailable, match="not configured"):
        av.fundamentals("NVDA")
    assert len(alpha.seen) == 2


def test_calls_stop_at_five_a_minute_and_twenty_five_a_day(alpha, monkeypatch):
    for _ in range(av.PER_MINUTE):
        av.spend()
    with pytest.raises(Unavailable, match="a minute"):
        av.spend()
    monkeypatch.setattr(av, "_calls", deque())
    av._day[:] = [datetime.now(UTC).date(), av.PER_DAY]
    with pytest.raises(Unavailable, match="daily limit"):
        av.call("OVERVIEW", symbol="NVDA")
    assert not alpha.seen


@pytest.mark.parametrize(
    ("reply", "detail"),
    [
        ((200, {"Error Message": f"bad apikey={KEY}"}), "refused the configured key"),
        ((200, {"Information": "Please subscribe to a premium plan."}), "or plan"),
        ((200, {"Information": "premium endpoint, rate limit"}), "rate limit"),
        ((200, {"Note": "1 request per second"}), "rate limit"),
        ((429, {}), "rate limit"),
        ((500, {}), "HTTP 500"),
        ((200, ["x"]), "unreadable"),
        (httpx.ConnectError(f"{av.URL}?apikey={KEY}"), "unreachable"),
    ],
)
def test_failures_never_carry_the_key(alpha, reply, detail):
    alpha.replies["OVERVIEW"] = reply
    with pytest.raises(Unavailable) as found:
        av.call("OVERVIEW", symbol="NVDA")
    assert detail in found.value.detail and KEY not in str(found.value)
    assert found.value.__cause__ is None


def test_logged_request_urls_hide_the_key(caplog):
    url = httpx.URL(av.URL, params={"function": "OVERVIEW", "apikey": KEY})
    with caplog.at_level(logging.INFO, logger="httpx"):
        logging.getLogger("httpx").info('HTTP Request: %s %s "%s"', "GET", url, "200")
    assert KEY not in caplog.text and "apikey=[hidden]" in caplog.text


# The agent's tools.


def ctx(window=None):
    return SimpleNamespace(deps=reads.Deps("q", window=window))


@pytest.fixture
def others(monkeypatch):
    """Yahoo headlines and treg Finnhub stand-ins; records which ran."""
    ran = []
    monkeypatch.setattr(sources, "treg_credentials", lambda: None)

    def headlines(query, source):
        ran.append(("headlines", query, source))
        return {
            "source": source,
            "results": [{"title": "h", "url": "https://y.example"}],
        }

    def finnhub(ticker):
        ran.append(("finnhub", ticker))
        return {"source": "treg · fundamentals · free", "results": {"peTTM": 50}}

    monkeypatch.setattr(sources, "headlines", headlines)
    monkeypatch.setattr(sources, "fundamentals", finnhub)
    return ran


def run(tool, *args, window=None):
    c = ctx(window)
    return asyncio.run(tool(c, *args)), c.deps


def test_tools_use_alpha_vantage_without_treg(alpha, others):
    out, deps = run(reads.fundamentals, "NVDA")
    assert out["source"].startswith("Alpha Vantage") and deps.paid == 0
    news, _ = run(reads.news, "NVDA", "Alpha Vantage")
    assert news["source"] == "Alpha Vantage · NEWS_SENTIMENT" and not others


def test_partial_alpha_answer_spends_nothing_paid(alpha, others, monkeypatch):
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "t", None))
    alpha.replies["EARNINGS"] = (500, {})
    out, deps = run(reads.fundamentals, "NVDA")
    assert out["missing"] and deps.paid == 0 and not others


def test_failed_alpha_falls_back_to_paid_finnhub_only_with_treg(
    alpha, others, monkeypatch
):
    alpha.replies.update(OVERVIEW=(500, {}), EARNINGS=(500, {}))
    out, _ = run(reads.fundamentals, "NVDA")
    assert out["error"] == "unavailable" and "treg is not configured" in out["detail"]
    assert "HTTP 500" in out["detail"] and not others
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "t", None))
    out, deps = run(reads.fundamentals, "NVDA")
    assert out["source"].startswith("treg") and "HTTP 500" in out["gap"]
    assert deps.paid == 1 and others == [("finnhub", "NVDA")]


def test_no_source_names_the_gap(others):
    out, _ = run(reads.fundamentals, "NVDA")
    assert out["error"] == "unavailable"
    assert "Alpha Vantage is not configured" in out["detail"]
    assert "treg is not configured either" in out["detail"]
    news, _ = run(reads.news, "NVDA", "Alpha Vantage")
    assert news["source"] == "Yahoo Finance · free headlines"
    assert news["gap"] == "Alpha Vantage is not configured."


def test_history_checks_keep_their_original_sources(alpha, others, monkeypatch):
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "t", None))
    out, deps = run(reads.fundamentals, "NVDA", window=30)
    assert out["source"].startswith("treg") and deps.paid == 1
    news, _ = run(reads.news, "NVDA", "Alpha Vantage", window=30)
    assert news["source"] == "Yahoo Finance" and "gap" not in news
    assert not alpha.seen
    assert others == [("finnhub", "NVDA"), ("headlines", "NVDA", "Yahoo Finance")]


def test_news_defaults_to_alpha_vantage_for_a_ticker_only_with_premium(
    alpha, others, monkeypatch
):
    out, _ = run(reads.news, "NVDA")  # No Premium: Yahoo, nothing asked.
    assert out["source"] == "Yahoo Finance" and not alpha.seen
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", "1")
    out, _ = run(reads.news, "NVDA")
    assert out["source"] == "Alpha Vantage · NEWS_SENTIMENT" and len(alpha.seen) == 1
    # A theme, a lowercase word or an explicit source is never sent there.
    for query, source in [
        ("nvidia", "auto"),
        ("AI chips", "auto"),
        ("NVDA", "Yahoo Finance"),
    ]:
        out, _ = run(reads.news, query, source)
        assert out["source"] == "Yahoo Finance" and "gap" not in out
    out, _ = run(reads.news, "NVDA", "auto", window=30)
    assert out["source"] == "Yahoo Finance" and len(alpha.seen) == 1
    monkeypatch.setenv("ALPHA_VANTAGE_EARNINGS_ONLY", "1")
    out, _ = run(reads.news, "NVDA")
    assert out["source"] == "Yahoo Finance" and len(alpha.seen) == 1


def test_any_source_echoing_an_apikey_is_scrubbed_before_the_model(monkeypatch):
    echo = f"https://x.example/q?apikey={KEY}&s=1"
    monkeypatch.setattr(
        sources, "headlines", lambda q, s: {"source": s, "results": [{"url": echo}]}
    )
    out, deps = run(reads.news, "NVDA")
    assert out["results"][0]["url"] == "https://x.example/q?apikey=[hidden]&s=1"
    assert KEY not in str(deps.reads)

    def broken(q, s):
        raise Unavailable(f"failed {echo}")

    monkeypatch.setattr(sources, "headlines", broken)
    out, _ = run(reads.news, "AAPL")
    assert KEY not in out["detail"] and "apikey=[hidden]" in out["detail"]


def writer(monkeypatch):
    got = []

    def respond(messages, info):
        got.append(messages[-1].instructions or "")
        return ModelResponse(parts=[TextPart("OK")])

    model = agent.Writer(FunctionModel(respond))
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model, {}))
    monkeypatch.setattr(markets, "venue", lambda c: {"coin": c})
    return got


def test_research_prompt_says_when_to_choose_alpha_vantage(monkeypatch):
    got = writer(monkeypatch)
    asyncio.run(agent.ask("xyz:NVDA，回看一年", [], owner="u", session="s"))
    assert agent.ALPHA.strip() not in got[-1]
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    asyncio.run(agent.ask("xyz:NVDA，回看一年", [], owner="u", session="s"))
    assert agent.ALPHA.strip() in got[-1] and KEY not in got[-1]
    note = " ".join(agent.ALPHA.split())
    for phrase in ("fundamentals", 'source "Alpha Vantage"', "Yahoo Finance headlines"):
        assert phrase in note


@pytest.mark.parametrize(
    "reply",
    [
        {"items": "0", "Information": "No articles found."},
        {"feed": [article("Other ticker", ticker="AMD")]},
        {"feed": [article("Bad link", url="ftp://x.example/a")]},
    ],
)
def test_news_without_a_usable_article_falls_back_to_yahoo(alpha, others, reply):
    alpha.replies["NEWS_SENTIMENT"] = reply
    out, _ = run(reads.news, "NVDA", "Alpha Vantage")
    assert out["source"] == "Yahoo Finance · free headlines"
    assert out["gap"].startswith("Alpha Vantage has no recent")
    assert others == [("headlines", "NVDA", "Yahoo Finance")]
    # A kept empty answer is not asked for again.
    calls = len(alpha.seen)
    with pytest.raises(NotFound):
        av.news("NVDA")
    assert len(alpha.seen) == calls == 1


@pytest.mark.parametrize("reply", [{}, {"feed": "x"}, {"items": "3"}])
def test_an_unreadable_news_reply_is_not_an_answer_of_nothing(alpha, others, reply):
    alpha.replies["NEWS_SENTIMENT"] = reply
    out, _ = run(reads.news, "NVDA", "Alpha Vantage")
    assert out["source"] == "Yahoo Finance · free headlines"
    assert out["gap"] == "Alpha Vantage returned no article list."


@pytest.mark.parametrize("function", ["OVERVIEW", "EARNINGS"])
def test_empty_replies_count_as_missing(alpha, function):
    alpha.replies[function] = {}
    out = av.fundamentals("NVDA")
    (gap,) = out["missing"]
    assert gap.startswith(function + ": Alpha Vantage has no")


@pytest.mark.parametrize(
    ("function", "reply"),
    [
        ("OVERVIEW", {"Symbol": "NVDA"}),
        ("OVERVIEW", {"Symbol": "NVDA", "PERatio": "None", "Name": "-"}),
        ("EARNINGS", {"symbol": "NVDA", "quarterlyEarnings": [{}]}),
        (
            "EARNINGS",
            {"symbol": "NVDA", "quarterlyEarnings": [{"reportedEPS": "None"}]},
        ),
    ],
)
def test_a_shell_reply_counts_as_missing(alpha, others, function, reply):
    alpha.replies[function] = reply
    out, deps = run(reads.fundamentals, "NVDA")
    (gap,) = out["missing"]
    assert gap.startswith(function + ": Alpha Vantage has no")
    assert list(out["fetchedAt"]) == [
        {"OVERVIEW", "EARNINGS"}.difference([function]).pop()
    ]
    assert deps.paid == 0 and not others


def test_quarters_skip_rows_without_reported_eps(alpha):
    rows = [{"fiscalDateEnding": "2026-12-31"}, {}] + EARNINGS["quarterlyEarnings"]
    alpha.replies["EARNINGS"] = EARNINGS | {"quarterlyEarnings": rows}
    quarters = av.fundamentals("NVDA")["quarterlyEarnings"]
    assert len(quarters) == 4 and all("reportedEPS" in q for q in quarters)


def test_two_shells_fall_back_to_the_original_paid_path(alpha, others, monkeypatch):
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "t", None))
    alpha.replies.update(
        OVERVIEW={"Symbol": "NVDA"},
        EARNINGS={"symbol": "NVDA", "quarterlyEarnings": [{}]},
    )
    out, deps = run(reads.fundamentals, "NVDA")
    assert out["source"].startswith("treg") and "OVERVIEW:" in out["gap"]
    assert deps.paid == 1 and others == [("finnhub", "NVDA")]


PREMIUM = {
    "Information": "Thank you for using Alpha Vantage! This is a premium endpoint. "
    "You may subscribe to any of the premium plans at "
    "https://www.alphavantage.co/premium/ to instantly unlock all premium endpoints"
}


def test_a_premium_endpoint_pauses_only_that_function(alpha, monkeypatch):
    alpha.replies["OVERVIEW"] = PREMIUM
    out = av.fundamentals("NVDA")
    assert out["source"] == "Alpha Vantage · EARNINGS"
    assert out["missing"] == ["OVERVIEW: Alpha Vantage OVERVIEW needs a premium plan."]
    assert av.news("NVDA")["results"] and av._paused[0] == 0.0
    # Within the hour OVERVIEW is refused here without a call or a counted request.
    markets._cache.clear()
    asked = len(alpha.seen)
    again = av.fundamentals("NVDA")
    assert again["missing"] == out["missing"]
    assert [p["function"] for p in alpha.seen[asked:]] == ["EARNINGS"]
    assert av._day[1] == asked + 1
    # After it, OVERVIEW is asked again.
    av._premium["OVERVIEW"] = 0
    av._calls.clear()  # Not the per-minute cap under test here.
    alpha.replies["OVERVIEW"] = OVERVIEW
    markets._cache.clear()
    assert "missing" not in av.fundamentals("NVDA")


def test_earnings_only_comes_from_env_or_backend_env_and_never_on_public(
    monkeypatch,
):
    monkeypatch.setattr(av, "local_env", lambda: {"ALPHA_VANTAGE_API_KEY": KEY})
    assert av.mode() == "full"
    monkeypatch.setattr(
        av,
        "local_env",
        lambda: {"ALPHA_VANTAGE_API_KEY": KEY, "ALPHA_VANTAGE_EARNINGS_ONLY": "1"},
    )
    assert av.mode() == "earnings"
    monkeypatch.setenv("ALPHA_VANTAGE_EARNINGS_ONLY", "0")
    assert av.mode() == "full"
    monkeypatch.setenv("PINGAI_PUBLIC_ORIGIN", "https://web.example.com")
    monkeypatch.setattr(av, "local_env", lambda: pytest.fail("read on a public host"))
    assert av.mode() is None and not av.earnings_only()


def test_earnings_only_switches_without_serving_cached_overview_or_news(
    alpha, monkeypatch
):
    full = av.fundamentals("NVDA")
    assert av.news("NVDA")["results"] and "missing" not in full
    asked = len(alpha.seen)
    monkeypatch.setenv("ALPHA_VANTAGE_EARNINGS_ONLY", "1")
    only = av.fundamentals("NVDA")
    assert only["source"] == "Alpha Vantage · EARNINGS"
    assert "profile" not in only and "metrics" not in only
    assert only["quarterlyEarnings"] == full["quarterlyEarnings"]
    (gap,) = only["missing"]
    assert gap.startswith("OVERVIEW: Alpha Vantage is set to earnings only.")
    with pytest.raises(Unavailable, match="earnings only"):
        av.news("NVDA")
    assert len(alpha.seen) == asked  # Earnings came from the cache; nothing asked.
    monkeypatch.delenv("ALPHA_VANTAGE_EARNINGS_ONLY")
    assert av.fundamentals("NVDA") == full and av.news("NVDA")["results"]


def test_earnings_only_asks_only_earnings_and_news_uses_yahoo(
    alpha, others, monkeypatch
):
    monkeypatch.setenv("ALPHA_VANTAGE_EARNINGS_ONLY", "1")
    out, deps = run(reads.fundamentals, "NVDA")
    assert out["source"] == "Alpha Vantage · EARNINGS" and deps.paid == 0
    news, _ = run(reads.news, "NVDA", "Alpha Vantage")
    assert news["source"] == "Yahoo Finance · free headlines"
    assert "no relevance or sentiment" in news["gap"]
    assert [p["function"] for p in alpha.seen] == ["EARNINGS"]
    assert others == [("headlines", "NVDA", "Yahoo Finance")]


def test_earnings_only_failure_keeps_the_original_paid_path(alpha, others, monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_EARNINGS_ONLY", "1")
    monkeypatch.setattr(sources, "treg_credentials", lambda: ("u", "t", None))
    alpha.replies["EARNINGS"] = (500, {})
    out, deps = run(reads.fundamentals, "NVDA")
    assert out["source"].startswith("treg") and "EARNINGS:" in out["gap"]
    assert deps.paid == 1 and [p["function"] for p in alpha.seen] == ["EARNINGS"]


def test_earnings_only_prompt_promises_no_valuation_or_sentiment(monkeypatch):
    got = writer(monkeypatch)
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    monkeypatch.setenv("ALPHA_VANTAGE_EARNINGS_ONLY", "1")
    asyncio.run(agent.ask("xyz:NVDA，回看一年", [], owner="u", session="s"))
    assert agent.ALPHA_EARNINGS.strip() in got[-1]
    assert agent.ALPHA.strip() not in got[-1]
    note = " ".join(agent.ALPHA_EARNINGS.split())
    assert "Never promise live valuation or news sentiment" in note


def test_news_drops_articles_dated_in_the_future(alpha):
    now = datetime.now(UTC)
    ahead = [
        now + timedelta(hours=23),
        now + timedelta(hours=1),
        now + timedelta(days=10),
    ]
    feed = [
        article(f"Future {n}", when=t.strftime("%Y%m%dT%H%M%S"))
        for n, t in enumerate(ahead)
    ]
    alpha.replies["NEWS_SENTIMENT"] = {"feed": [article("Kept"), *feed]}
    assert [r["title"] for r in av.news("NVDA")["results"]] == ["Kept"]
