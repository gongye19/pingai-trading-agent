"""Alpha Vantage first for research prices, on fixed replies. No network, no key."""

import time as clock
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.automation import alpha_vantage as av
from app.automation import signals
from app.conversation import progress, tools
from app.market import alpha_prices, market_data, markets, quotes

KEY = "TESTKEY0123456789"
# A Wednesday evening in New York, after the close: the last session is Tuesday's
# 22 December bar's successor, 23 December, which is "today" and never counted.
NOW = datetime(2026, 12, 23, 20, 0, tzinfo=alpha_prices.NEW_YORK)
LAST = date(2026, 12, 22)


def weekdays(end, count):
    days, day = [], end
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return days[::-1]


def row(price):
    p = Decimal(str(price))
    return {
        "1. open": str(p),
        "2. high": str(p + 2),
        "3. low": str(p - 2),
        "4. close": str(p + 1),
        "5. volume": "10",
    }


def daily(symbol="NVDA", days=None, price=lambda i: 100 + i / 10):
    days = weekdays(LAST, 100) if days is None else days
    return {
        "Meta Data": {
            "1. Information": "Daily Prices (open, high, low, close) and Volumes",
            "2. Symbol": symbol,
            "3. Last Refreshed": str(days[-1]),
            "4. Output Size": "Compact",
            "5. Time Zone": "US/Eastern",
        },
        "Time Series (Daily)": {
            str(d): row(round(price(i), 2)) for i, d in enumerate(days)
        },
    }


def coins(market="USD", days=None):
    days = days or [LAST - timedelta(days=i) for i in range(400)][::-1]
    return {
        "Meta Data": {
            "1. Information": "Daily Prices and Volumes for Digital Currency",
            "2. Digital Currency Code": "BTC",
            "3. Digital Currency Name": "Bitcoin",
            "4. Market Code": market,
            "5. Market Name": "United States Dollar",
            "6. Last Refreshed": str(days[-1]),
            "7. Time Zone": "UTC",
        },
        "Time Series (Digital Currency Daily)": {
            str(d): row(90000 + i) for i, d in enumerate(days)
        },
    }


def weekly(split_at=None):
    fridays = [date(2026, 12, 18) - timedelta(weeks=i) for i in range(300)][::-1]
    rows = {}
    for i, day in enumerate(fridays):
        price = Decimal(50) + Decimal(i) / 2
        factor = Decimal("0.5") if split_at is not None and i < split_at else 1
        rows[str(day)] = row(price) | {
            "5. adjusted close": str((price + 1) * factor),
            "6. volume": "1",
            "7. dividend amount": "0.0000",
        }
    return {
        "Meta Data": {
            "1. Information": "Weekly Adjusted Prices and Volumes",
            "2. Symbol": "NVDA",
            "4. Time Zone": "US/Eastern",
        },
        "Weekly Adjusted Time Series": rows,
    }


QUOTE = {
    "Global Quote": {
        "01. symbol": "NVDA",
        "05. price": "181.2500",
        "07. latest trading day": "2026-12-23",
    }
}
SEARCH = {
    "bestMatches": [
        {
            "1. symbol": "NVDA",
            "2. name": "NVIDIA Corp",
            "3. type": "Equity",
            "4. region": "United States",
            "8. currency": "USD",
        },
        {
            "1. symbol": "NVD.DEX",
            "2. name": "NVIDIA Corp",
            "3. type": "Equity",
            "4. region": "XETRA",
            "8. currency": "EUR",
        },
    ]
}


def yahoo_chart(ticker):
    """A Yahoo daily chart ending yesterday by the real clock, priced from 200."""
    crypto = ticker.endswith("-USD")
    today = datetime.now(UTC).date()
    days = [today - timedelta(days=i) for i in range(400, 0, -1)]
    closes = [200 + i / 100 for i in range(len(days))]
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": ticker,
                        "currency": "USD",
                        "instrumentType": "CRYPTOCURRENCY" if crypto else "EQUITY",
                        "exchangeTimezoneName": "UTC" if crypto else "America/New_York",
                        "regularMarketPrice": 250.5,
                        "regularMarketTime": int(clock.time()) - 60,
                        "longName": "Yahoo Name",
                    },
                    "timestamp": [
                        int(
                            datetime(
                                d.year, d.month, d.day, 14, 30, tzinfo=UTC
                            ).timestamp()
                        )
                        for d in days
                    ],
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": [c + 1 for c in closes],
                                "low": [c - 1 for c in closes],
                                "close": closes,
                            }
                        ]
                    },
                }
            ]
        }
    }


@pytest.fixture
def alpha(monkeypatch):
    """A key with Alpha Vantage prices on, fixed replies per function, Yahoo behind
    them, and the New York clock at NOW. Records every request by source."""
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", KEY)
    monkeypatch.setenv("ALPHA_VANTAGE_PRICES", "1")
    monkeypatch.setattr(markets, "_cache", {})
    monkeypatch.setattr(quotes, "_kept", OrderedDict())
    alpha_prices.reset()
    monkeypatch.setattr(
        alpha_prices, "now", lambda zone=NOW.tzinfo: NOW.astimezone(zone)
    )
    replies = {
        "TIME_SERIES_DAILY": daily(),
        "DIGITAL_CURRENCY_DAILY": coins(),
        "TIME_SERIES_WEEKLY_ADJUSTED": weekly(),
        "GLOBAL_QUOTE": QUOTE,
        "SYMBOL_SEARCH": SEARCH,
    }
    asked, yahoo = [], []

    def get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        request = httpx.Request("GET", url)
        if url == av.URL:
            asked.append(params)
            assert timeout is alpha_prices.TIMEOUT and params["apikey"] == KEY
            reply = replies[params["function"]]
            if callable(reply):
                reply = reply(params)
            if isinstance(reply, Exception):
                raise reply
            status, body = reply if isinstance(reply, tuple) else (200, reply)
            return httpx.Response(status, json=body, request=request)
        yahoo.append(url)
        if "finance/search" in url:
            body = {
                "quotes": [
                    {"symbol": "NVDA", "shortname": "NVIDIA", "quoteType": "EQUITY"}
                ]
            }
        else:
            body = yahoo_chart(url.rsplit("/", 1)[-1])
        return httpx.Response(200, json=body, request=request)

    monkeypatch.setattr(httpx, "get", get)
    return SimpleNamespace(replies=replies, asked=asked, yahoo=yahoo)


def functions(alpha):
    return [p["function"] for p in alpha.asked]


def from_yahoo(result, reason):
    assert result["venue"] == "yahoo" and result["source"].startswith("Yahoo")
    assert result["fallbackReason"] == reason
    # Every close is Yahoo's: nothing from Alpha Vantage is mixed in.
    assert all(c >= 200 for c in result["closes"])


def test_off_by_default_reads_only_yahoo(alpha, monkeypatch):
    monkeypatch.delenv("ALPHA_VANTAGE_PRICES")
    result = tools.price_history("NVDA", 30)
    assert result["venue"] == "yahoo" and "fallbackReason" not in result
    assert not alpha.asked and alpha.yahoo


def test_auto_history_is_alpha_vantage_when_it_covers_the_window(alpha):
    result = tools.price_history("NVDA", 30)
    assert result["venue"] == "alpha-vantage" and "fallbackReason" not in result
    assert result["source"] == (
        "Alpha Vantage · TIME_SERIES_DAILY · completed daily bars"
    )
    dates = [date.fromisoformat(d) for d in result["dates"]]
    assert dates[0] >= NOW.date() - timedelta(days=30) and dates[-1] == LAST
    assert len(dates) == len(weekdays(LAST, 30)) - sum(
        d < NOW.date() - timedelta(days=30) for d in weekdays(LAST, 30)
    )
    assert result["closes"][-1] == 100 + 99 / 10 + 1
    assert functions(alpha) == ["TIME_SERIES_DAILY"] and not alpha.yahoo
    assert alpha.asked[0]["outputsize"] == "compact"
    tools.price_history("NVDA", 60)  # The same cached reply answers again.
    assert len(alpha.asked) == 1


def test_explicit_yahoo_and_testnet_never_ask_alpha_vantage(alpha):
    result = tools.price_history("NVDA", 30, "yahoo")
    assert result["venue"] == "yahoo" and "fallbackReason" not in result
    assert not alpha.asked


def test_today_is_never_counted_even_after_the_close(alpha):
    days = weekdays(NOW.date(), 100)  # Ends with today's finished session.
    alpha.replies["TIME_SERIES_DAILY"] = daily(days=days)
    result = tools.price_history("NVDA", 30)
    assert result["dates"][-1] == str(LAST)


def gap(days):
    return [d for d in days if not date(2026, 12, 1) <= d <= date(2026, 12, 12)]


def repeated():
    reply = daily()
    reply["Time Series (Daily)"]["2026-12-21 16:00:00"] = row(150)
    return reply


def broken_last():
    reply = daily()
    reply["Time Series (Daily)"][str(LAST)]["2. high"] = "1"
    return reply


@pytest.mark.parametrize(
    ("days", "reply", "reason"),
    [
        (200, daily(), "incomplete"),  # Compact holds about 100 sessions.
        (30, daily(days=gap(weekdays(LAST, 100))), "incomplete"),
        (30, daily(days=weekdays(LAST, 100)[-3:]), "incomplete"),
        (30, repeated(), "no_data"),
        (30, broken_last(), "no_data"),
        (30, daily(days=weekdays(date(2026, 12, 10), 100)), "out_of_date"),
        (30, daily(symbol="NVDL"), "unsupported_symbol"),
        (30, daily(price=lambda i: 200 if i < 90 else 100), "split"),
        (
            30,
            {"Note": "Thank you. Our standard API rate limit is 25 per day."},
            "limit",
        ),
        (30, {"Information": "Please visit premium plans."}, "no_access"),
        (30, {"message": "demo data", "data": [{"symbol": "AAPL"}]}, "no_data"),
        (30, {"Error Message": "Invalid API call."}, "unsupported_symbol"),
        (30, httpx.ReadTimeout("slow"), "unavailable"),
        (30, (500, {}), "unavailable"),
        (30, (429, {}), "limit"),
        (30, {"Meta Data": {"2. Symbol": "NVDA"}}, "no_data"),
    ],
)
def test_any_doubt_answers_wholly_from_yahoo(alpha, days, reply, reason):
    alpha.replies["TIME_SERIES_DAILY"] = reply
    from_yahoo(tools.price_history("NVDA", days), reason)


def test_a_limit_reply_pauses_every_later_read(alpha):
    alpha.replies["TIME_SERIES_DAILY"] = {"Note": "rate limit is 5 per minute"}
    from_yahoo(tools.price_history("NVDA", 30), "limit")
    from_yahoo(tools.price_history("AAPL", 30), "limit")
    assert len(alpha.asked) == 1


def test_other_tickers_go_straight_to_yahoo(alpha):
    for symbol in ("^GSPC", "BRK-B", "0700.HK"):
        result = tools.price_history(symbol, 30)
        assert result["venue"] == "yahoo"
        assert result["fallbackReason"] == "unsupported_symbol"
    assert not alpha.asked


def test_caps_come_from_local_settings(alpha, monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_PER_DAY", "1")
    assert tools.price_history("NVDA", 30)["venue"] == "alpha-vantage"
    from_yahoo(tools.price_history("AAPL", 30), "limit")
    assert len(alpha.asked) == 1
    assert av.limits() == (av.PER_MINUTE, 1)
    monkeypatch.setenv("ALPHA_VANTAGE_PER_DAY", "zero")
    assert av.limits() == (av.PER_MINUTE, av.PER_DAY)


def test_concurrent_reads_share_one_call(alpha):
    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(lambda _: tools.price_history("NVDA", 30), range(6)))
    assert {r["venue"] for r in found} == {"alpha-vantage"}
    assert len(alpha.asked) == 1


def test_crypto_reads_usd_daily_bars_with_no_day_missing(alpha):
    result = tools.price_history("BTC", 365)
    assert result["source"].startswith("Alpha Vantage · DIGITAL_CURRENCY_DAILY")
    assert result["zone"] == "UTC" and result["dates"][-1] == str(LAST)
    assert alpha.asked[0] | {"apikey": ""} == {
        "function": "DIGITAL_CURRENCY_DAILY",
        "symbol": "BTC",
        "market": "USD",
        "apikey": "",
    }
    alpha_prices.reset()
    alpha.replies["DIGITAL_CURRENCY_DAILY"] = coins(market="EUR")
    from_yahoo(tools.price_history("BTC", 30), "unsupported_symbol")
    alpha_prices.reset()
    days = [LAST - timedelta(days=i) for i in range(400) if i != 5][::-1]
    alpha.replies["DIGITAL_CURRENCY_DAILY"] = coins(days=days)
    from_yahoo(tools.price_history("BTC", 30), "incomplete")


def test_a_quote_is_a_close_only_while_the_market_is_shut(alpha, monkeypatch):
    found = tools.quote("NVDA")
    assert found == {
        "symbol": "NVDA",
        "price": "181.2500",
        "source": "Alpha Vantage · GLOBAL_QUOTE close 2026-12-23",
        "venue": "alpha-vantage",
        "tradingDay": "2026-12-23",
        "priceType": "close",
    }
    trading = NOW.replace(hour=11)
    monkeypatch.setattr(alpha_prices, "now", lambda zone=None: trading)
    found = tools.quote("NVDA")
    assert found["venue"] == "yahoo" and found["priceType"] == "latest"
    assert found["fallbackReason"] == "out_of_date" and len(alpha.asked) == 1


def test_an_older_close_is_not_the_current_price(alpha):
    alpha.replies["GLOBAL_QUOTE"] = {
        "Global Quote": QUOTE["Global Quote"] | {"07. latest trading day": "2026-12-22"}
    }
    found = tools.quote("NVDA")
    assert found["venue"] == "yahoo" and found["fallbackReason"] == "out_of_date"


def test_a_testnet_coin_keeps_its_mid(alpha, monkeypatch):
    monkeypatch.setattr(markets, "mid", lambda row: Decimal("3000.5"))
    found = tools.quote("ETH")
    assert found["venue"] == "hyperliquid-testnet" and found["priceType"] == "mid"
    assert "fallbackReason" not in found and not alpha.asked


def test_search_keeps_us_tickers_and_otherwise_asks_yahoo(alpha):
    found = tools.search_symbols("nvidia")
    assert found["source"] == "Alpha Vantage · SYMBOL_SEARCH"
    assert [m["symbol"] for m in found["matches"]] == ["NVDA"]
    alpha.replies["SYMBOL_SEARCH"] = {"bestMatches": SEARCH["bestMatches"][1:]}
    found = tools.search_symbols("nvidia germany")
    assert found["venue"] == "yahoo" and found["fallbackReason"] == "no_data"
    assert found["source"] == "Yahoo Finance search"


def test_90d_chart_is_alpha_vantage_closes_with_their_own_time(alpha):
    chart = quotes.chart("NVDA", "90D")
    assert (chart.venue, chart.source, chart.fallbackReason) == (
        "alpha-vantage",
        "Alpha Vantage",
        None,
    )
    assert chart.previousClose is None and chart.interval == "1d"
    assert chart.asOf == datetime(2026, 12, 22, 21, 0, tzinfo=UTC)
    assert chart.price == chart.points[-1].price == Decimal("110.9")
    assert chart.points[0].t.date() >= (NOW - timedelta(days=90)).date()
    assert functions(alpha) == ["TIME_SERIES_DAILY"] and not alpha.yahoo


def test_5y_chart_uses_weekly_bars_only_without_a_split(alpha):
    chart = quotes.chart("NVDA", "5Y")
    assert chart.venue == "alpha-vantage" and chart.interval == "1wk"
    assert functions(alpha) == ["TIME_SERIES_WEEKLY_ADJUSTED"]
    quotes._kept.clear()
    alpha_prices.reset()
    alpha.replies["TIME_SERIES_WEEKLY_ADJUSTED"] = weekly(split_at=280)
    chart = quotes.chart("NVDA", "5Y")
    assert (chart.venue, chart.fallbackReason) == ("yahoo", "split")


def test_intraday_and_other_tickers_chart_from_yahoo(alpha):
    for symbol, period, reason in [
        ("NVDA", "1D", "no_access"),
        ("NVDA", "30D", "no_access"),
        ("BTC", "5Y", "no_access"),
        ("^NDX", "90D", "unsupported_symbol"),
    ]:
        chart = quotes.chart(symbol, period)
        assert (chart.venue, chart.source, chart.fallbackReason) == (
            "yahoo",
            "Yahoo Finance",
            reason,
        )
    assert not alpha.asked


def test_a_public_host_never_prefers_alpha_vantage(alpha, monkeypatch):
    monkeypatch.setenv("PINGAI_PUBLIC_ORIGIN", "https://example.test")
    chart = quotes.chart("NVDA", "90D")
    assert chart.venue == "yahoo" and chart.fallbackReason is None
    assert tools.price_history("NVDA", 30)["venue"] == "yahoo"
    assert not alpha.asked


def test_backtests_alerts_and_strategies_keep_their_sources(alpha):
    data = market_data.series("NVDA", "yahoo", "fail")
    assert data.source == "Yahoo Finance"
    price, label = signals.quote("NVDA")
    assert label.startswith("Yahoo Finance")
    assert not alpha.asked


def test_progress_names_the_source_and_why(alpha):
    done = progress.completed("read_price_history", tools.price_history("NVDA", 30))
    assert done["detail"]["venue"] == "alpha-vantage"
    alpha.replies["TIME_SERIES_DAILY"] = {"Note": "rate limit per minute"}
    alpha_prices.reset()
    done = progress.completed("read_price_history", tools.price_history("AAPL", 30))
    assert done["detail"] | {"count": 0, "price": 0} == {
        "count": 0,
        "price": 0,
        "venue": "yahoo",
        "fallbackReason": "limit",
    }
    done = progress.completed("search_tickers", tools.search_symbols("nvidia"))
    assert done["detail"]["venue"] == "yahoo"
    assert progress.REASONS == alpha_prices.REASONS
    odd = progress.completed("check_price", {"price": "1", "venue": "elsewhere"})
    assert "venue" not in odd["detail"]


def test_a_failing_read_is_asked_once_for_every_caller(alpha, monkeypatch):
    def slow(*args, **kwargs):
        clock.sleep(0.12)
        raise httpx.ReadTimeout("slow")

    real = httpx.get

    def get(url, params=None, **kwargs):
        if url == av.URL:
            alpha.asked.append(params)
            slow()
        return real(url, params=params, **kwargs)

    monkeypatch.setattr(httpx, "get", get)
    with ThreadPoolExecutor(5) as pool:
        found = list(pool.map(lambda _: tools.price_history("DELL", 30), range(5)))
    assert {r["fallbackReason"] for r in found} == {"unavailable"}
    assert len(alpha.asked) == 1
    from_yahoo(tools.price_history("DELL", 60), "unavailable")
    assert len(alpha.asked) == 1


@pytest.mark.parametrize(
    ("function", "read"),
    [
        ("TIME_SERIES_DAILY", lambda: tools.price_history("NVDA", 30)),
        ("TIME_SERIES_WEEKLY_ADJUSTED", lambda: quotes.chart("NVDA", "5Y")),
        ("GLOBAL_QUOTE", lambda: tools.quote("NVDA")),
        ("SYMBOL_SEARCH", lambda: tools.search_symbols("nvidia")),
    ],
)
def test_each_read_remembers_a_failure_briefly(alpha, monkeypatch, function, read):
    alpha.replies[function] = (500, {})
    for _ in range(3):
        quotes._kept.clear()
        read()
    assert functions(alpha) == [function]
    later = clock.monotonic() + alpha_prices.FAILED + 1
    monkeypatch.setattr(alpha_prices, "clock", SimpleNamespace(monotonic=lambda: later))
    quotes._kept.clear()
    read()  # Past FAILED seconds the source is asked again.
    assert functions(alpha) == [function, function]


@pytest.mark.parametrize("order", [("BTC-USD", "BTC"), ("BTC", "BTC-USD")])
def test_btc_and_btc_usd_chart_the_same_asset(alpha, order):
    for symbol in order:
        chart = quotes.chart(symbol, "90D")
        assert (chart.symbol, chart.venue, chart.market) == (
            symbol,
            "alpha-vantage",
            "crypto",
        )
    assert functions(alpha) == ["DIGITAL_CURRENCY_DAILY"]
    assert alpha.asked[0]["symbol"] == "BTC"
    assert tools.price_history("BTC-USD", 30)["venue"] == "alpha-vantage"


def test_kept_replies_are_capped(alpha, monkeypatch):
    monkeypatch.setattr(alpha_prices, "LISTS", 2)
    tools.price_history("NVDA", 30)
    alpha.replies["SYMBOL_SEARCH"] = (500, {})
    for text in ("a", "b", "c"):
        tools.search_symbols(text)
    assert list(alpha_prices._lists) == ["alpha:SEARCH:b", "alpha:SEARCH:c"]
    # Typing searches never evicts a price.
    assert list(alpha_prices._kept) == ["alpha:DAILY:NVDA"]


def priced_in(*units):
    """Digital currency rows carrying only the given currencies, EUR first."""
    reply = coins()
    rows = reply["Time Series (Digital Currency Daily)"]
    for day, values in rows.items():
        out = {}
        for unit in units:
            scale = Decimal(7) if unit == "EUR" else Decimal(1)
            for n, name in (("1", "open"), ("2", "high"), ("3", "low"), ("4", "close")):
                key = f"{n}. {name}"
                out[f"{n}{unit[0].lower()}. {name} ({unit})"] = str(
                    Decimal(values[key]) * scale
                )
        rows[day] = out
    return reply


def test_crypto_reads_only_dollar_prices(alpha):
    alpha.replies["DIGITAL_CURRENCY_DAILY"] = priced_in("EUR", "USD")
    found = tools.price_history("BTC", 30)
    assert found["venue"] == "alpha-vantage" and found["closes"][-1] == 90000 + 399 + 1
    alpha_prices.reset()
    alpha.replies["DIGITAL_CURRENCY_DAILY"] = priced_in("EUR")
    from_yahoo(tools.price_history("BTC", 30), "no_data")


def test_a_daily_read_never_takes_another_series(alpha):
    reply = daily()
    reply["Time Series (5min)"] = reply.pop("Time Series (Daily)")
    alpha.replies["TIME_SERIES_DAILY"] = reply
    from_yahoo(tools.price_history("NVDA", 30), "no_data")


# Premium: full split-adjusted daily bars, weeks built from them, delayed intraday.


def adjusted(days=None, price=lambda i, day: 100, split=None, extra=None):
    """Full daily bars; `split` maps a day to its split coefficient."""
    days = weekdays(LAST, 1400) if days is None else days
    split = split or {}
    series = {}
    for i, day in enumerate(days):
        series[str(day)] = row(price(i, day)) | {
            "5. adjusted close": "1.00",
            "6. volume": "10",
            "7. dividend amount": "0.5000",
            "8. split coefficient": str(split.get(day, "1.0")),
        }
    series |= extra or {}
    return {
        "Meta Data": {
            "1. Information": "Daily Time Series with Splits and Dividend Events",
            "2. Symbol": "NVDA",
            "5. Time Zone": "US/Eastern",
        },
        "Time Series (Daily)": series,
    }


def session_bars(day, minutes, price=100, start=time(9, 30), end=time(16)):
    out, t, i = {}, datetime.combine(day, start), 0
    while t.time() < end:
        out[t.strftime("%Y-%m-%d %H:%M:%S")] = row(price + i / 100)
        t += timedelta(minutes=minutes)
        i += 1
    return out


def stock_intraday(days, info="DATA DELAYED BY 15 MINUTES", zone="US/Eastern", **kw):
    def reply(params):
        interval = params["interval"]
        minutes = int(interval.removesuffix("min"))
        series = {}
        for day in days:
            series |= session_bars(day, minutes, **kw)
        return {
            "Meta Data": {
                "1. Information": f"Intraday ({interval}) prices - {info}",
                "2. Symbol": "NVDA",
                "4. Interval": interval,
                "6. Time Zone": zone,
            },
            "Time Series (" + interval + ")": series,
        }

    return reply


@pytest.fixture
def premium(alpha, monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_PREMIUM", "1")
    alpha.replies["TIME_SERIES_DAILY_ADJUSTED"] = adjusted()
    alpha.replies["TIME_SERIES_INTRADAY"] = stock_intraday(weekdays(NOW.date(), 25))
    return alpha


def test_premium_daily_divides_by_later_splits_and_ignores_dividends(premium):
    split = date(2026, 12, 1)
    premium.replies["TIME_SERIES_DAILY_ADJUSTED"] = adjusted(
        price=lambda i, day: 99 if day >= split else 199,
        split={split: 2},
        # Today's bar and a future one never change a price, however odd.
        extra={
            str(NOW.date()): row(999) | {"8. split coefficient": "4"},
            str(NOW.date() + timedelta(days=7)): row(149)
            | {"8. split coefficient": "10"},
        },
    )
    result = tools.price_history("NVDA", 90)
    assert set(result["closes"]) == {100.0} and result["closes"][-1] == 100.0
    assert "TIME_SERIES_DAILY_ADJUSTED" in result["source"]
    assert "split-adjusted" in result["source"]
    assert premium.asked[0]["outputsize"] == "full"


def no_factor():
    data = adjusted()
    data["Time Series (Daily)"][str(LAST)].pop("8. split coefficient")
    return data


HUGE = dict.fromkeys(("1. open", "2. high", "3. low", "4. close"), "1E+30")


@pytest.mark.parametrize(
    "data",
    [
        no_factor,
        lambda: adjusted(split={LAST: "0"}),
        lambda: adjusted(
            extra={str(LAST): row(1) | HUGE | {"8. split coefficient": "1"}}
        ),
    ],
)
def test_an_unusable_split_factor_or_number_falls_back_whole(premium, data):
    premium.replies["TIME_SERIES_DAILY_ADJUSTED"] = data()
    from_yahoo(tools.price_history("NVDA", 30), "no_data")


def test_premium_5y_is_weeks_of_daily_bars_dated_by_the_last_session(premium):
    chart = quotes.chart("NVDA", "5Y")
    assert (chart.venue, chart.interval, chart.priceType) == (
        "alpha-vantage",
        "1wk",
        "close",
    )
    assert chart.asOf == datetime(2026, 12, 22, 21, 0, tzinfo=UTC)
    weeks = [p.t.date().isocalendar()[:2] for p in chart.points]
    assert len(weeks) == len(set(weeks)) and chart.points[-1].t.date().weekday() == 0
    assert functions(premium) == ["TIME_SERIES_DAILY_ADJUSTED"]


def test_1d_is_delayed_bars_with_the_previous_session_close(premium):
    chart = quotes.chart("NVDA", "1D")
    assert (chart.venue, chart.interval, chart.priceType) == (
        "alpha-vantage",
        "5m",
        "delayed",
    )
    assert len(chart.points) == 78
    assert {p.t.date() for p in chart.points} == {date(2026, 12, 23)}
    assert chart.asOf == datetime(2026, 12, 23, 20, 55, tzinfo=UTC)
    assert chart.previousClose == Decimal("101.77")  # 22 December's 15:55 bar.
    asked = premium.asked[0]
    assert (asked["interval"], asked["entitlement"], asked["extended_hours"]) == (
        "5min",
        "delayed",
        "false",
    )


def test_7d_and_30d_need_every_session_in_the_window(premium):
    chart = quotes.chart("NVDA", "7D")
    assert chart.venue == "alpha-vantage" and chart.interval == "30m"
    assert chart.asOf == datetime(2026, 12, 23, 20, 30, tzinfo=UTC)
    quotes._kept.clear()
    alpha_prices.reset()
    days = [d for d in weekdays(NOW.date(), 25) if d != date(2026, 12, 18)]
    premium.replies["TIME_SERIES_INTRADAY"] = stock_intraday(days)
    assert quotes.chart("NVDA", "7D").fallbackReason == "incomplete"
    quotes._kept.clear()
    alpha_prices.reset()
    premium.replies["TIME_SERIES_INTRADAY"] = stock_intraday(weekdays(NOW.date(), 10))
    assert quotes.chart("NVDA", "30D").fallbackReason == "incomplete"


def test_previous_close_is_empty_without_the_session_before(premium):
    days = [date(2026, 12, 21), date(2026, 12, 23)]
    premium.replies["TIME_SERIES_INTRADAY"] = stock_intraday(days)
    chart = quotes.chart("NVDA", "1D")
    assert chart.venue == "alpha-vantage" and chart.previousClose is None


@pytest.mark.parametrize(
    "reply, reason",
    [
        (stock_intraday([LAST, NOW.date()], end=time(13)), "out_of_date"),
        (stock_intraday([LAST, NOW.date()], start=time(9, 25)), "incomplete"),
        (stock_intraday([LAST, NOW.date()], start=time(10, 30)), "incomplete"),
        (stock_intraday([LAST, NOW.date()], zone="Asia/Tokyo"), "no_data"),
        (
            stock_intraday([LAST, NOW.date()], info="DATA DELAYED BY 30 MINUTES"),
            "no_access",
        ),
        (stock_intraday([LAST, NOW.date()], info="NOT DELAYED"), "no_access"),
    ],
)
def test_any_intraday_doubt_charts_wholly_from_yahoo(premium, reply, reason):
    premium.replies["TIME_SERIES_INTRADAY"] = reply
    chart = quotes.chart("NVDA", "1D")
    assert (chart.venue, chart.fallbackReason, chart.priceType) == (
        "yahoo",
        reason,
        "latest",
    )


def test_an_overnight_jump_is_not_shown_as_a_fall(premium):
    split = stock_intraday([LAST], price=200)
    after = stock_intraday([NOW.date()])

    def reply(params):
        data = split(params)
        key = next(k for k in data if k.startswith("Time Series"))
        data[key] |= after(params)[key]
        return data

    premium.replies["TIME_SERIES_INTRADAY"] = reply
    assert quotes.chart("NVDA", "1D").fallbackReason == "split"


def test_bars_newer_than_the_delay_are_never_shown(premium, monkeypatch):
    trading = NOW.replace(hour=11)
    monkeypatch.setattr(alpha_prices, "now", lambda zone=None: trading.astimezone(zone))
    premium.replies["TIME_SERIES_INTRADAY"] = stock_intraday(
        [LAST, NOW.date()], end=time(11, 30)
    )
    chart = quotes.chart("NVDA", "1D")
    assert chart.venue == "alpha-vantage" and chart.priceType == "delayed"
    assert chart.asOf == datetime(2026, 12, 23, 15, 45, tzinfo=UTC)


def crypto_intraday(skip=None):
    start = datetime(2026, 12, 23, 0, 0)
    series, t = {}, start
    while t <= datetime(2026, 12, 24, 0, 40):
        if t != skip:
            series[t.strftime("%Y-%m-%d %H:%M:%S")] = row(90000)
        t += timedelta(minutes=5)
    return {
        "Meta Data": {
            "1. Information": "Crypto Intraday (5min) Time Series",
            "2. Digital Currency Code": "BTC",
            "4. Market Code": "USD",
            "7. Interval": "5min",
            "9. Time Zone": "UTC",
        },
        "Time Series Crypto (5min)": series,
    }


def test_crypto_1d_is_its_latest_5_minute_bars(premium):
    premium.replies["CRYPTO_INTRADAY"] = crypto_intraday()
    chart = quotes.chart("BTC", "1D")
    assert (chart.venue, chart.priceType, chart.interval) == (
        "alpha-vantage",
        "latest",
        "5m",
    )
    assert chart.asOf == datetime(2026, 12, 24, 0, 40, tzinfo=UTC)
    assert len(chart.points) == 9 and chart.previousClose == Decimal("90001")
    assert quotes.chart("BTC", "7D").fallbackReason == "no_access"
    quotes._kept.clear()
    alpha_prices.reset()
    premium.replies["CRYPTO_INTRADAY"] = crypto_intraday(
        skip=datetime(2026, 12, 24, 0, 10)
    )
    assert quotes.chart("BTC", "1D").fallbackReason == "incomplete"


def test_premium_quote_is_delayed_only_when_marked(premium, monkeypatch):
    trading = NOW.replace(hour=11)
    monkeypatch.setattr(alpha_prices, "now", lambda zone=None: trading)
    premium.replies["GLOBAL_QUOTE"] = {
        "Global Quote - DATA DELAYED BY 15 MINUTES": QUOTE["Global Quote"]
    }
    found = tools.quote("NVDA")
    assert found["priceType"] == "delayed" and found["tradingDay"] == "2026-12-23"
    assert "asOf" not in found and "delayed 15 min" in found["source"]
    assert premium.asked[0]["entitlement"] == "delayed"
    done = progress.completed("check_price", found)
    assert done["detail"]["priceType"] == "delayed"
    alpha_prices.reset()
    premium.replies["GLOBAL_QUOTE"] = QUOTE
    found = tools.quote("NVDA")
    assert found["venue"] == "yahoo" and found["fallbackReason"] == "no_data"


def test_turning_premium_off_never_serves_its_kept_chart(premium, monkeypatch):
    assert quotes.chart("NVDA", "1D").venue == "alpha-vantage"
    monkeypatch.delenv("ALPHA_VANTAGE_PREMIUM")
    chart = quotes.chart("NVDA", "1D")
    assert chart.venue == "yahoo" and chart.fallbackReason == "no_access"


def test_a_price_kept_while_trading_is_never_called_the_close(premium, monkeypatch):
    clock = [NOW.replace(hour=16, minute=14, second=50)]
    monkeypatch.setattr(alpha_prices, "now", lambda zone=None: clock[0])
    marked = "Global Quote - DATA DELAYED BY 15 MINUTES"
    premium.replies["GLOBAL_QUOTE"] = {marked: QUOTE["Global Quote"]}
    assert tools.quote("NVDA")["priceType"] == "delayed"
    clock[0] = NOW.replace(hour=16, minute=15, second=5)
    premium.replies["GLOBAL_QUOTE"] = {
        "Global Quote": QUOTE["Global Quote"] | {"05. price": "149.0000"}
    }
    found = tools.quote("NVDA")
    assert (found["priceType"], found["price"]) == ("close", "149.0000")
    assert functions(premium) == ["GLOBAL_QUOTE", "GLOBAL_QUOTE"]
