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
from app.conversation import tools
from app.market import alpha_prices, market_data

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
CLAUSE = re.compile(r"[，。！？、；?!,;：:\n]+|\.(?=\s|$)")
# Addresses and long numbers never belong in a search query.
PRIVATE = re.compile(r"\S+@\S+|https?://\S+|\b\w*\d{4,}\w*\b", re.I)
# What precedes these words is who holds the opinion, not what it is about.
ASKING = re.compile(r"你们?(?:觉得|认为|怎么看)|怎么看")
OPINION = re.compile(
    r"觉得|认为|感觉|担心|怀疑|听说|说|想知道|看看|看|问|分析|评估|讨论|聊聊|"
    r"\b(?:thinks?|feel|believes?|guess|says?|said|told|heard|wonder|worried)\b",
    re.I,
)
FILLER = re.compile(
    r"我(?:手里|持有|重仓)|市场(?=是不是|会不会|是否)|是不是|会不会|是否|有点|有些|实在|真的|确实|一下|"
    r"现在|目前|已经|最近|当前|但是|不过|这么|那么|这个|那个|这家|那家|"
    r"公司|股票|股价|市值|业务|增长|潜力|未来|"
    r"估值|高估|低估|泡沫|太贵|贵了|便宜了|值不值|值这个价|"
    r"[太过偏很][高低]|[高低]了|如何|太(?![阳平])|[被了吗呢吧啊呀的很但是都]"
)
PERSONAL = re.compile(
    r"[我你您他她咱俺]|自己|老婆|老公|爸|妈|父亲|母亲|父母|儿子|女儿|孩子|朋友|同事|"
    r"工资|薪水|房贷|房租|病|"
    r"\b(?:my|our|we|me|us|your|his|her|their|he|she|wife|husband|boss|friend|"
    r"salary|rent|mortgage)\b",
    re.I,
)
COMPANY = re.compile(r"公司|股票|股价|[A-Za-z]")
STOP = set(
    "i i'm im think feel believe guess is are was were be been the a an too so very "
    "really quite overvalued undervalued over-valued under-valued overpriced "
    "over-priced valuation valuations bubble priced in it its it's stock stocks "
    "share shares company now getting seems seem looks look feels to of do does you "
    "what about how expensive that this and or but with after given than from at on "
    "for by if whether why high low still currently right".split()
)
INDICES = ("^GSPC", "^IXIC", "^VIX")
FRESH_DAYS = 45
QUOTE_DAYS = 5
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
    """The one short name being valued, or "" when it is unclear. This text leaves
    the server, so a personal or ambiguous sentence is never sent."""
    text = PRIVATE.sub(" ", question.replace("’", "'"))
    clauses = [c for c in CLAUSE.split(text) if c.strip()]
    for n, clause in enumerate(clauses):
        view = VALUATION.search(clause)
        if not view:
            continue
        before, after = clause[: view.start()], clause[view.end() :]
        name = entity(before)
        if name is None and re.search(r"估|valu", view[0], re.I):
            name = entity(after, first=True)
        if name is None and n and COMPANY.search(clauses[n - 1]):
            # "Anthropic 这家公司，我觉得被高估了"
            name = entity(clauses[n - 1])
        if name:
            return name
    return ""


def entity(text, first=False):
    """The name in a fragment, "" if it is personal or unclear, None if empty."""
    text = FILLER.sub(" ", OPINION.split(ASKING.sub(" ", text))[-1])
    if PERSONAL.search(text):
        return ""
    runs = [[]]
    for word in re.findall(r"[A-Za-z][A-Za-z0-9.&'-]*|[^A-Za-z\s]+", text):
        word = re.sub(r"'s$", "", word, flags=re.I).rstrip(".'-")
        if word.isascii() and word[:1].isalpha() and word.lower() not in STOP:
            runs[-1].append(word)
        else:
            runs.append([])
    if runs := [r for r in runs if r]:
        run = runs[0 if first else -1]
        name = " ".join(run)
        return name if len(run) <= 3 and len(name) <= 40 else ""
    names = re.findall(r"[\u4e00-\u9fff]{2,}", text)
    if not names:
        return None
    return names[0] if len(names) == 1 and len(names[0]) <= 8 else ""


def recent(items, now):
    """Titled headlines from the last FRESH_DAYS, newest first; none from the future."""
    cutoff = now - timedelta(days=FRESH_DAYS)
    dated = []
    for item in items or []:
        try:
            title = item["title"].strip()
            stamp = datetime.fromisoformat(str(item["date"]).replace("Z", "+00:00"))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        if title and cutoff <= stamp <= now:
            dated.append((stamp, title, item))
    dated.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {"title": t, "url": i.get("url"), "date": s.date().isoformat()}
        for s, t, i in dated[:8]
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


def current(label, now):
    """The quote label carries a time no older than QUOTE_DAYS and not ahead of now."""
    found = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d) UTC", label or "")
    try:
        stamp = datetime.fromisoformat(found[1]).replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return False
    return now - timedelta(days=QUOTE_DAYS) <= stamp <= now


def listing(name, now):
    """Ticker matches for the name, from the same source chat search uses. Only an
    equity whose name matches is quoted, and only with a current dated price;
    anything else leaves the listing unknown. An Alpha Vantage match is priced by
    Alpha Vantage (or Yahoo when it cannot); a Yahoo match only by Yahoo, so a slow
    or refused Alpha Vantage is never asked twice in one turn."""
    found = tools.search_symbols(name)
    matches = found.get("matches", [])[:8]
    item = {
        "source": found.get("source", "Yahoo Finance search"),
        "query": name,
        "matches": [m | {"nameMatches": named(m, name)} for m in matches],
    }
    item |= {k: found[k] for k in ("venue", "fallbackReason") if found.get(k)}
    equity = next(
        (
            m
            for m in matches
            if str(m.get("type")).upper() == "EQUITY" and named(m, name)
        ),
        None,
    )
    if not equity:
        return item | {"note": "No name-matched stock found; listing unverified"}
    symbol = equity["symbol"]
    try:
        if found.get("venue") == alpha_prices.VENUE:
            quote = tools.quote(symbol)
        else:
            price, label = market_data.latest(symbol)
            quote = {"symbol": symbol, "price": price, "source": label}
            quote |= {"venue": "yahoo", "priceType": "latest"}
    except Exception:
        problem = "unavailable"
    else:
        # Alpha Vantage's own checks keep only today's or the last session's price.
        if quote.get("venue") == alpha_prices.VENUE or current(quote["source"], now):
            keep = ("symbol", "price", "source", "venue", "priceType", "tradingDay")
            keep += ("fallbackReason",)
            return item | {"quote": {k: quote[k] for k in keep if quote.get(k)}}
        problem = "undated or outdated"
    return item | {
        "quote": {"symbol": symbol, "error": problem},
        "note": f"No quote dated within {QUOTE_DAYS} days; price unknown",
    }


def jobs(kind, name, question, now):
    if kind == "valuation":
        return [
            ("Yahoo Finance · headlines", lambda: news(name, "Yahoo Finance", now)),
            ("Hacker News · headlines", lambda: news(name, "Hacker News", now)),
            ("Yahoo Finance search", lambda: listing(name, now)),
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
