"""Free, dated evidence fetched before the model answers an opinion or a worry.

A valuation remark ("I think X is overvalued") or a vague market worry used to get
a reply from memory. Fetch recent headlines, ticker matches and month-to-date index
moves first, label every item with its source and date, and let a failed source
become an explicit unknown. Nothing here is hard-coded per company, signs or trades.
"""

import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.automation import signals, sources
from app.contracts import _NEGATED_ORDER, _ORDER
from app.market import market_data

VALUATION = re.compile(
    r"高估|低估|估值|泡沫|太贵|贵了|便宜了|值不值|值这个价|"
    r"\b(?:over-?valued|under-?valued|over-?priced|valuations?|bubble|"
    r"priced in|too expensive)\b",
    re.I,
)
WORRY = re.compile(
    r"担心|担忧|害怕|焦虑|恐慌|不安|紧张|没底|"
    r"\b(?:worr(?:y|ied|ying)|nervous|scared|anxious|afraid|concerned|fear(?:ful)?)\b",
    re.I,
)
MARKET = re.compile(
    r"市场|行情|股市|大盘|美股|币圈|经济|加密|"
    r"\b(?:markets?|stocks?|equities|economy|crypto)\b",
    re.I,
)
CRYPTO = re.compile(r"币圈|加密|比特币|\b(?:crypto|bitcoin|btc)\b", re.I)
OFFLINE = re.compile(
    r"不(?:要|用|需要)?联网|别联网|不(?:要|用)?(?:上网|搜索|查资料|查新闻)|别(?:搜|查)|离线|"
    r"\b(?:offline|no (?:web|internet|search)|without (?:searching|browsing|the "
    r"internet)|don['’]t (?:search|browse|look (?:it )?up))\b",
    re.I,
)
FILLER = re.compile(
    r"我觉得|我认为|我感觉|我看|感觉|觉得|认为|是不是|是否|有点|有些|实在|真的|确实|"
    r"现在|目前|已经|估值|高估|低估|泡沫|太贵|贵了|便宜了|值不值|值这个价|"
    r"你怎么看|怎么看|如何|被|了|吗|呢|吧|啊|呀|的|太|很|"
    r"[，。！？、?!,.:：;；\"'“”‘’()（）\s]+"
)
STOP = set(
    "i i'm im think feel believe guess is are was were be been the a an too so very "
    "really quite overvalued undervalued over-valued under-valued overpriced "
    "over-priced valuation valuations bubble priced in it its it's stock stocks "
    "share shares company now getting seems seem looks look to me of do you what "
    "about how expensive that this".split()
)
INDICES = ("^GSPC", "^IXIC", "^VIX")
FRESH_DAYS = 45
SECONDS = 12


def topic(question):
    """("valuation", subject), ("market", None) or None. Orders and offline
    requests keep their own handling."""
    if OFFLINE.search(question):
        return None
    if _ORDER.search(_NEGATED_ORDER.sub(" ", question)):
        return None
    if VALUATION.search(question):
        name = subject(question)
        return ("valuation", name) if name else None
    if WORRY.search(question) and MARKET.search(question):
        return ("market", None)
    return None


def subject(question):
    words = [
        w
        for w in re.findall(r"[A-Za-z][A-Za-z0-9.&'-]*", question)
        if w.lower() not in STOP
    ]
    if words:
        return " ".join(words[:3])
    rest = FILLER.sub(" ", re.sub(r"[A-Za-z0-9]+", " ", question)).strip()
    return rest.split()[0] if rest.split() else ""


def recent(items, now):
    cutoff = now - timedelta(days=FRESH_DAYS)
    dated = []
    for item in items or []:
        try:
            stamp = datetime.fromisoformat(str(item["date"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        if cutoff <= stamp <= now + timedelta(days=1):
            dated.append((stamp, item))
    dated.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {"title": i.get("title"), "url": i.get("url"), "date": s.date().isoformat()}
        for s, i in dated[:8]
    ]


def news(query, source, now):
    return {
        "source": f"{source} · headlines",
        "query": query,
        "results": recent(signals.headlines(query, source), now),
    }


def pct(old, new):
    return format(((new - old) * 100 / old).quantize(Decimal("0.01")), "f")


def move(symbol):
    """Month-to-date change from the previous month's last close; 30 days when the
    month has no completed bar yet."""
    data = market_data.series(symbol, "yahoo", "skip")
    today = datetime.now(ZoneInfo(data.zone)).date()
    start = today.replace(day=1)
    before = [b for b in data.bars if b.day < start]
    during = [b for b in data.bars if b.day >= start]
    window = "month-to-date"
    if not before or not during:
        window = "last 30 days"
        span = [b for b in data.bars if b.day >= today - timedelta(days=30)]
        if len(span) < 2:
            raise market_data.MissingData(f"No recent completed bars for {symbol}")
        base, last = span[0], span[-1]
    else:
        base, last = before[-1], during[-1]
    return {
        "source": data.source + " · completed daily bars",
        "symbol": symbol,
        "window": window,
        "from": base.day.isoformat(),
        "to": last.day.isoformat(),
        "startClose": str(base.close),
        "lastClose": str(last.close),
        "changePct": pct(base.close, last.close),
    }


def named(match, name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    have = re.findall(r"[a-z0-9]+", (match.get("name") or "").lower())
    return bool(words) and all(w in have for w in words)


def listing(name):
    """Ticker matches for the name. Only an equity whose name matches is quoted;
    futures, tokens and look-alike names are listed, never priced as the company."""
    found = market_data.search(name)
    matches = found.get("matches", [])[:8]
    item = {
        "source": found.get("source", "Yahoo Finance search"),
        "query": name,
        "matches": [m | {"nameMatches": named(m, name)} for m in matches],
    }
    equity = next(
        (m for m in matches if m.get("type") == "EQUITY" and named(m, name)), None
    )
    if equity:
        try:
            price, label = market_data.latest(equity["symbol"])
            item["quote"] = {
                "symbol": equity["symbol"],
                "price": price,
                "source": label,
            }
        except Exception:
            item["quote"] = {"symbol": equity["symbol"], "error": "unavailable"}
    return item


def jobs(kind, name, question, now):
    if kind == "valuation":
        return [
            ("Yahoo Finance · headlines", lambda: news(name, "Yahoo Finance", now)),
            ("Hacker News · headlines", lambda: news(name, "Hacker News", now)),
            ("Yahoo Finance search", lambda: listing(name)),
        ]
    tasks = [(f"Yahoo Finance · {s}", (lambda s=s: move(s))) for s in INDICES] + [
        ("U.S. Treasury yields", sources.treasury_yields),
        (
            "Yahoo Finance · headlines",
            lambda: news("stock market", "Yahoo Finance", now),
        ),
    ]
    if CRYPTO.search(question):
        tasks.append(("Crypto Fear & Greed", lambda: sources.crypto_sentiment(30)))
    return tasks


def plain(value):
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def gather(found, question, progress=None):
    """Each source runs once in parallel; failures and timeouts become error items.
    `progress(n, label, result)` sees source n start (result None) and finish."""
    kind, name = found
    now = datetime.now(UTC)
    tasks = jobs(kind, name, question, now)
    items = []
    pool = ThreadPoolExecutor(max_workers=len(tasks))
    progress = progress or (lambda *args: None)

    def finished(n, label, future):
        failed = future.cancelled() or future.exception()
        progress(n, label, {"error": "unavailable"} if failed else future.result())

    try:
        futures = [(label, pool.submit(fn)) for label, fn in tasks]
        for n, (label, future) in enumerate(futures):
            progress(n, label, None)
            future.add_done_callback(lambda f, n=n, label=label: finished(n, label, f))
        wait([f for _, f in futures], timeout=SECONDS)
        for n, (label, future) in enumerate(futures):
            if not future.done():
                items.append({"source": label, "error": "timeout"})
                progress(n, label, items[-1])
                continue
            try:
                data = future.result()
            except Exception:
                items.append({"source": label, "error": "unavailable"})
                continue
            data = plain(dict(data))
            data.setdefault("source", label)
            if "results" in data and not data["results"]:
                data["note"] = f"No dated items in the last {FRESH_DAYS} days"
            items.append(data)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    useful = [i for i in items if "error" not in i and not i.get("note")]
    status = (
        "unavailable"
        if not useful
        else "ok"
        if len(useful) == len(items)
        else "partial"
    )
    report = {
        "kind": kind,
        "asOf": now.isoformat(timespec="seconds"),
        "status": status,
        "items": items,
    }
    if name:
        report["subject"] = name
    return report


GUIDE = """
context.research, when present, was fetched for this message before you answered.
Start from it: give a grounded view first, citing each fact's date and source, then
ask which scope to examine next (for example a period, peer or metric). Items with
error, a note or status unavailable are unknown: say so and give no firm verdict.
A company counts as listed only when an EQUITY match whose name matches has a dated
quote. Otherwise say its listing is unverified, never that it is private. Never
invent a ticker or price a future, token or similar name as the company. For a view
of this month use changePct over its window, not a single price. This turn is
research only: no cards, trades, ideas or backtests.
"""
