"""Rules for a pending idea check, strategy backtest, price alert or conditional
order (tracking). No database, no model.

A draft holds terms the user stated (source user) and terms the assistant offered
for missing ones (source offer). A reading changes it only with words found in
the user's own message, and numbers must be readable from those words. Every
change makes a new version and voids an earlier offer or confirmation. A draft
may start when it is complete, the message asks to go ahead, nothing blocks it,
and every term is the user's own or the user confirmed this exact version.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.contracts import CRYPTO
from app.conversation import idea_window
from app.conversation.interpreter import TERMS, Reading, Terms

REQUIRED = {
    "strategy": ("symbols", "window", "side", "entry", "hold", "capital", "amount"),
    "idea": ("symbols", "window", "hypothesis"),
    "alert": ("symbols", "trigger"),
    "tracking": ("symbols", "trigger", "trade", "amount"),
    "news": ("search", "source"),
}
# The terms each kind of task holds. A term a reading gives for another kind is
# not part of this task and is left out.
WATCH = ("symbols", "trigger", "lasts", "cadence", "market")
KINDS = {
    "strategy": (
        "symbols",
        "window",
        "side",
        "entry",
        "basis",
        "hold",
        "capital",
        "amount",
        "benchmark",
    ),
    "idea": ("symbols", "window", "benchmark", "hypothesis"),
    "alert": WATCH,
    "tracking": (*WATCH, "trade", "amount", "leverage", "margin", "reduce"),
    "news": ("search", "source", "cadence", "daily"),
}
# Terms carried over when the user turns a pending task into another kind.
CARRIED = {
    "strategy": ("symbols", "window"),
    "idea": ("symbols", "window"),
    "alert": WATCH,
    "tracking": WATCH,
    "news": ("search", "source", "daily"),
}
START = frozenset({"new", "update", "confirm"})
MAX_HOLD = 365
MIN_STRATEGY_DAYS = 7
BASES = {
    "previous_close": "Previous close",
    "session_open": "Session open",
    "5_sessions_ago": "5 sessions ago",
    "20_session_high": "20-session high",
}


@dataclass
class Outcome:
    """What one reading did. act is None when there was no valid reading."""

    draft: dict | None
    act: str | None
    changed: bool = False
    confirmed: bool = False
    cancelled: bool = False
    rejected: list[str] = field(default_factory=list)


# Numbers as written: 100, 1,000, 2.5, -5, 1万, 10k, 一万五千, 三点五, 百分之三.
ARABIC = re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(万|千|百|亿|[kKmM](?![A-Za-z]))?")
CHINESE = re.compile(r"[零〇一二两三四五六七八九十百千万亿点]+")
# A quote may not cut a longer number: "10" is not in "100", "1" not in "1万",
# "000" not in "1,000". A comma or period is part of a number only between digits.
NUMERAL = frozenset("0123456789零〇一二两三四五六七八九十百千万亿点")
JOINS = frozenset(".,")
SIGNS = frozenset("-−")
SCALES = frozenset("km万千百亿")
# The unit written right beside a number in the user's words (spaces removed,
# lower case). A dollar amount or price may name only dollars; a quantity only the
# asset; a percent move only a percent. Another unit beside the same number
# conflicts, and nothing is guessed.
AFTER = (
    ("usd", re.compile(r"\$|美元|美金|usdc?(?![a-z])|dollars?|bucks|u(?![a-z])")),
    ("percent", re.compile(r"%|percent|pct")),
    ("contract", re.compile(r"张|手|contracts?|lots?")),
    ("base", re.compile(r"股|份|枚|个币|shares?|units?|coins?")),
    (
        "currency",
        re.compile(r"[€£¥]|欧元|英镑|日元|人民币|港[币元]|元|eur|gbp|jpy|cny|rmb|hkd"),
    ),
    # A length of time or a multiple is never a price, a size or a percent.
    (
        "time",
        re.compile(
            r"天|日|周|星期|个?月|季度|年|秒|分钟|分鐘|小时|小時|钟头|"
            r"days?|weeks?|months?|quarters?|years?|secs?|seconds?|mins?|minutes?|"
            r"hours?|hrs?|[dhw](?![a-z])"
        ),
    ),
    ("multiple", re.compile(r"倍|[x×](?![a-z])")),
)
BEFORE = (
    ("usd", re.compile(r"(?:\$|usdc?|美元|美金)$")),
    ("percent", re.compile(r"百分之$")),
    ("currency", re.compile(r"(?:[€£¥]|eur|gbp|jpy|cny|rmb|hkd|人民币|港[币元])$")),
    ("multiple", re.compile(r"(?:杠杆|槓桿|leverage) ?(?:[:=]|为|是|设为|设成)?$")),
)
UNITS = frozenset(kind for kind, _ in AFTER)
# Units that may not stand beside each kind of figure.
FOREIGN = {
    "usd": UNITS - {"usd"},
    "quantity": UNITS - {"base"},
    "contracts": UNITS - {"contract"},
    "percent": UNITS - {"percent"},
}
DIGIT = {c: n for n, c in enumerate("零一二三四五六七八九")} | {"〇": 0, "两": 2}
SMALL = {"十": 10, "百": 100, "千": 1000}
LARGE = {"万": 10_000, "亿": 100_000_000}
SCALE = {
    "万": 10_000,
    "千": 1000,
    "百": 100,
    "亿": 100_000_000,
    "k": 1000,
    "m": 1_000_000,
}


def chinese(text):
    whole, point, fraction = text.partition("点")
    total = section = digit = 0
    for c in whole:
        if c in DIGIT:
            digit = DIGIT[c]
        elif c in SMALL:
            section += (digit or 1) * SMALL[c]
            digit = 0
        else:
            total += (section + digit) * LARGE[c]
            section = digit = 0
    value = Decimal(total + section + digit)
    if point and fraction and all(c in DIGIT for c in fraction):
        value += Decimal("0." + "".join(str(DIGIT[c]) for c in fraction))
    return value


def tokens(text):
    """Each number written in the text: start, end and value without its sign."""
    for match in ARABIC.finditer(text):
        number, scale = match.groups()
        value = Decimal(number.replace(",", ""))
        if scale:
            value *= SCALE[scale.lower()]
        yield match.start(), match.end(), value
    words = text.replace("百分之", "   ")
    for match in CHINESE.finditer(words):
        word, start = match.group(), match.start()
        # A scale after digits ("1万") was read above; a lone 万 is no number.
        if (start and words[start - 1].isdigit()) or set(word) <= {"万", "亿", "点"}:
            continue
        try:
            yield start, match.end(), chinese(word)
        except (KeyError, InvalidOperation):
            continue


def figures(text):
    """Every number written in the text, with its sign and written scale."""
    found = set()
    for start, _, value in tokens(text):
        signed = (
            start
            and text[start - 1] in SIGNS
            and (start == 1 or not text[start - 2].isalnum())
        )
        found.add(-value if signed else value)
    return found


HALF = re.compile(r"半\s*个?\s*(年|月)|\bhalf\s+(?:a\s+)?(year|month)\b", re.I)


def durations(text):
    """Every length of time written in the text, in calendar days."""
    days, halves = set(), []
    for match in HALF.finditer(text):
        days.add(180 if (match[1] or match[2]).lower() in ("年", "year") else 15)
        halves.append(range(*match.span()))
    for match in idea_window.LENGTH.finditer(text):
        if any(match.start() in half for half in halves):
            continue  # "half a year" is not also "a year".
        count, unit = match.groups()
        factor = idea_window.FACTORS.get(unit.lower().removesuffix("s"), 1)
        days.add(idea_window.number(count.lower()) * factor)
    return days


def plain(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def places(quote, said):
    """Where the quote stands in the user's words, never inside a longer number."""
    q, s = plain(quote), plain(said)
    if not q:
        return

    def at(i):
        return s[i] if 0 <= i < len(s) else ""

    start = s.find(q)
    while start != -1:
        end = start + len(q)
        before, after = at(start - 1), at(end)
        cut = q[0] in NUMERAL and (
            (before and before in NUMERAL | SIGNS)
            or (before in JOINS and at(start - 2).isdigit())
        )
        cut = (
            cut
            or q[-1] in NUMERAL
            and (
                (after and after in NUMERAL | SCALES)
                or (after in JOINS and at(end + 1).isdigit())
            )
        )
        if not cut:
            yield start
        start = s.find(q, start + 1)


def located(quote, said):
    """The quote is in the user's words, and not as part of a longer number."""
    return next(places(quote, said), None) is not None


def spaced(text):
    """The text as plain() reads it, but with each run of spaces kept as one word
    break, and where each character of plain(text) stands in it."""
    out, index = [], []
    for c in unicodedata.normalize("NFKC", text):
        if c.isspace():
            if out and out[-1] != " ":
                out.append(" ")
            continue
        for folded in c.casefold():
            index.append(len(out))
            out.append(folded)
    return "".join(out), index


def beside(number, quote, said):
    """For each place the quote states this number: the user's words before it and
    after it, lower case. A space only ends a word ("15 USD instead"); the spaces
    right beside the number are dropped."""
    q = plain(quote)
    text, index = spaced(said)
    for start in places(quote, said):
        for i, j, value in tokens(q):
            if value == number:
                before = text[: index[start + i]].rstrip()
                yield before, text[index[start + j - 1] + 1 :].lstrip()


def units(number, quote, said, assets=()):
    """The units the user wrote beside this number, wherever the quote stands. The
    name of the asset itself right after a bare number counts as a quantity of that
    asset; after a written unit it names what is bought ($25 ETH is dollars)."""
    found = set()
    for before, after in beside(number, quote, said):
        here = {kind for kind, pattern in AFTER if pattern.match(after)}
        here |= {kind for kind, pattern in BEFORE if pattern.search(before)}
        if not here and any(after.startswith(a) for a in assets):
            here.add("base")
        found |= here
    return found


# A length of time written right after a number: 每 300 秒, every 5 minutes, 24小时.
# A Latin unit ends at any non-letter, Chinese included: 24h内, 每5min检查.
SECONDS = (
    (1, re.compile(r"秒|seconds?|secs?(?![a-z])|s(?![a-z])")),
    (60, re.compile(r"分钟|分鐘|分(?!之)|minutes?|mins?(?![a-z])")),
    (3600, re.compile(r"小时|小時|钟头|hours?|hrs?(?![a-z])|h(?![a-z])")),
)
# "每分钟", "every hour": a unit with no number is one of it.
EACH = re.compile(
    r"(?:每|every|oncean?|oncea|per|an?)(?:一|个|個|one|a)?"
    r"(秒|分钟|分鐘|小时|小時|second|minute|hour)|(hour|minute)ly"
)


def timed(quote, said):
    """Every length of time in seconds written in the quote with its own unit."""
    found = set()
    for _, _, number in tokens(plain(quote)):
        for _, after in beside(number, quote, said):
            found |= {number * k for k, rx in SECONDS if rx.match(after)}
    for words in EACH.findall(plain(quote)):
        word = "".join(words)
        found |= {k for k, rx in SECONDS if rx.match(word)}
    return found


# The unit an order's size must be written with: the trade is placed as stated.
ORDER_UNITS = {"usd": "usd", "quantity": "base", "contracts": "contract"}


def verified(name, term, said, kind=None, assets=()):
    """The quote is in the user's words and states the term's numbers. A trigger
    has two quotes of the user's words; its price may be proven by either, under
    the same checks (00: a reading may leave the price quote empty when the
    direction's words state both)."""
    if checked(name, term, said, kind, assets):
        return True
    if name == "trigger" and term.direction_quote:
        moved = term.model_copy(update={"quote": term.direction_quote})
        return checked(name, moved, said, kind, assets)
    return False


def checked(name, term, said, kind=None, assets=()):
    """One quote of the user's words states the term's numbers."""
    if name == "symbols":
        return all(verified("symbol", t, said) for t in term)
    if not located(term.quote, said):
        return False
    if name == "symbol":
        return named_as(term.ticker, term.quote, said)
    if name == "search":
        return plain(term.query) in plain(said)
    quote = unicodedata.normalize("NFKC", term.quote)
    numbers = figures(quote)

    def alone(number, unit):
        """The number is written, and no other kind of unit stands beside it."""
        beside_it = units(number, quote, said, assets)
        return number in numbers and not beside_it & FOREIGN[unit]

    if name == "window":
        return term.days in durations(quote)
    if name == "entry":
        return term.pct is None or term.pct in numbers
    if name == "basis":
        return term.sessions is None or term.sessions in numbers
    if name == "hold":
        return term.to_end or term.sessions in numbers | durations(quote)
    if name == "capital":
        return alone(term.usd, "usd")
    if name == "amount":
        if kind == "tracking":
            # An order's size names its own unit; a bare number is never guessed.
            need = ORDER_UNITS[term.unit]
            if need not in units(term.value, quote, said, assets):
                return False
        return alone(term.value, term.unit)
    if name == "trigger":
        if term.basis == "utc_open":
            return alone(term.price, "percent") and "percent" in units(
                term.price, quote, said
            )
        return alone(term.price, "usd")
    if name == "leverage":
        # Written as a multiple: 5倍, 5x, leverage 5.
        return "multiple" in units(term.times, quote, said, assets)
    if name == "lasts":
        days = {"today": None, "24h": 1, "7d": 7, "30d": 30}[term.period]
        if days is None:  # Today, with no other length written beside it.
            return not durations(quote) and not timed(quote, said)
        return days in durations(quote) or (
            days == 1 and 24 * 3600 in timed(quote, said)
        )
    if name == "cadence":
        return term.seconds in timed(quote, said)
    if name == "source":
        return bool(SOURCES[term.name].search(spaced(quote)[0]))
    if name == "daily":
        return term.at in clock(quote)
    return True  # A search topic: its words are the user's; the judge checks it.


# A code the user typed for an asset: xyz:NVDA, BTC, btc, ETH-USD. A longer word
# in lower or mixed case (Bitcoin, Nvidia, tesla) is a name, read by meaning.
CODE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Za-z]+:[A-Za-z0-9]+|[A-Z][A-Z0-9]{1,9}(?:-USD)?"
    r"|[a-z]{2,4}(?:-usd)?)(?![A-Za-z0-9])"
)


DEX = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]+:[A-Za-z0-9]+(?![A-Za-z0-9])")


def named_as(ticker, quote, said=""):
    """No asset code typed in the quote names another asset than the ticker. A
    quote cut from a longer code (NVDA of abc:NVDA) names that code. When the quote
    holds a code with its dex (xyz:NVDA), the ticker must be one of those exact
    markets; otherwise a bare code (NVDA, ETH) matches the same coin on any
    listing (xyz:NVDA, ETH-USD)."""
    quote = unicodedata.normalize("NFKC", quote)
    text = unicodedata.normalize("NFKC", said)
    codes = CODE.findall(quote)
    for cut in re.finditer(re.escape(quote.strip()), text, re.IGNORECASE):
        codes += [
            m[0]
            for m in DEX.finditer(text)
            if m.start() < cut.end() and cut.start() < m.end()
        ]
    if dexed := [c for c in codes if ":" in c]:
        return any(c.casefold() == ticker.casefold() for c in dexed)

    def base(code):
        return code.casefold().rsplit(":", 1)[-1].removesuffix("-usd")

    def same(code):
        if ":" in code:
            return code.casefold() == ticker.casefold()
        return base(code) == base(ticker)

    return not codes or any(same(c) for c in codes)


# Where a scheduled search reads: the name the user wrote for it.
SOURCES = {
    "Hacker News": re.compile(r"hacker ?news|(?<![a-z])hn(?![a-z])|黑客新闻"),
    "Yahoo Finance": re.compile(r"yahoo|雅虎"),
    "X": re.compile(r"(?<![a-z.])x(?![a-z])|twitter|推特"),
}
# A time of day: 9:30, 9点, 9点半, 9点15分, 9pm. 下午/晚上/pm moves 1-11 to the
# afternoon. Written-out numerals are not read: the server asks again.
CLOCK = re.compile(
    r"(?P<h>\d{1,2}) ?(?:[:：] ?(?P<m>\d{2})|(?:点|點|时|時) ?"
    r"(?:(?P<cm>\d{1,2}) ?分?|(?P<half>半))?)? ?(?P<ap>[ap]\.?m\.?)?"
)
LATER = re.compile(r"下午|晚上|傍晚|夜里|夜間|p\.?m")


CN_CLOCK = re.compile(r"([零〇一二两三四五六七八九十]+)(?=点|點|时|時|分)")


def clock(quote):
    """Every time of day written in the quote, as HH:MM."""
    text = CN_CLOCK.sub(lambda m: str(int(chinese(m[1]))), spaced(quote)[0])
    found = set()
    for m in CLOCK.finditer(text):
        if not (m["m"] or m["ap"] or re.match(r"\d{1,2} ?(?:点|點|时|時)", m[0])):
            continue  # A bare number is not a time.
        hour = int(m["h"])
        minute = int(m["m"] or m["cm"] or (30 if m["half"] else 0))
        later = (m["ap"] or "").startswith("p") or bool(LATER.search(text))
        if later and hour < 12:
            hour += 12
        elif (m["ap"] or "").startswith("a") and hour == 12:
            hour = 0
        if hour < 24 and minute < 60:
            found.add(f"{hour:02d}:{minute:02d}")
    return found


# A number the user wrote once cannot fill two of these terms.
MONEY = {"capital": "usd", "amount": "value", "trigger": "price", "leverage": "times"}


def doubled(accepted, said):
    """Terms whose number was written fewer times than the terms that use it."""
    claims = {}
    for name, field_name in MONEY.items():
        if name in accepted:
            number = Decimal(str(accepted[name]["value"][field_name]))
            claims.setdefault(number, []).append(name)
    written = [v for _, _, v in tokens(unicodedata.normalize("NFKC", said))]
    return [
        name
        for number, names in claims.items()
        if len(names) > written.count(number)
        for name in names
    ]


def dumped(term):
    if isinstance(term, list):
        return [t.model_dump(mode="json") for t in term]
    return term.model_dump(mode="json", exclude_none=True)


def value(draft, name):
    entry = (draft or {}).get("terms", {}).get(name)
    return entry["value"] if entry else None


def fresh(kind, question, terms=None):
    return {
        "id": None,
        "kind": kind,
        "version": 1,
        "state": "open",
        "terms": dict(terms or {}),
        "offered": None,
        "confirmed": None,
        "question": question[:3000],
        "work_id": None,
    }


def revised(draft, terms, force=False):
    """The same draft with new terms: a new version, any offer or confirmation void.
    `force` makes a new version for an attempted change that was not kept."""
    if terms == draft["terms"] and draft.get("id") is not None and not force:
        return draft, False
    return draft | {
        "terms": terms,
        "version": draft["version"] + (draft.get("id") is not None),
        "offered": None,
        "confirmed": None,
    }, True


def apply(draft, reading: Reading | None, said, question, started=None):
    """The open draft after this message. `said` is the user's text of this reply;
    `started` the conversation's latest started draft, which a change copies."""
    if reading is None:
        return Outcome(draft, None)
    if reading.task == "control":
        # Controls act on existing jobs once, from this message alone: no draft.
        return Outcome(draft, "other")
    act = reading.act
    changes = {n for n in TERMS if getattr(reading.terms, n) is not None}
    if act == "confirm" and (changes or reading.clear):
        act = "update"  # A change and an approval: the change needs a new look.
    # Cancelling or confirming something else, such as an alert, is not about it.
    about = bool(draft) and reading.task == draft["kind"]
    if act in ("cancel", "confirm") and draft and not about:
        return Outcome(draft, "other")
    if act == "cancel":
        if not about:
            return Outcome(draft, act)
        dropped = draft | {"state": "cancelled"}
        return Outcome(dropped, act, changed=True, cancelled=True)
    if act == "confirm":
        if (
            about
            and draft["offered"] == draft["version"]
            and not missing(draft)
            and not blocked(draft)
        ):
            confirmed = draft | {"confirmed": draft["version"]}
            return Outcome(confirmed, act, changed=True, confirmed=True)
        return Outcome(draft, act)
    # Terms stated while postponing are kept, but nothing runs this reply.
    merging = act in ("new", "update") or (
        act == "defer" and bool(changes or reading.clear)
    )
    if not merging or reading.task == "none":
        if act == "defer" and draft and (draft["offered"] or draft["confirmed"]):
            # Postponing voids what was offered or confirmed: starting later needs
            # the terms recapped and confirmed again.
            return Outcome(postponed(draft), act, changed=True)
        return Outcome(draft, act if reading.task != "none" else "other")
    kind = reading.task
    accepted, rejected = {}, []
    assets = named(reading, draft, started)
    for name in sorted(changes & set(KINDS[kind]), key=TERMS.index):
        term = getattr(reading.terms, name)
        if verified(name, term, said, kind, assets):
            accepted[name] = {"value": dumped(term), "source": "user"}
            if (
                name == "trigger"
                and term.direction
                and not (term.direction_quote and located(term.direction_quote, said))
            ):
                # A direction without the user's words for it is asked, never
                # taken and never turned around from the price.
                accepted[name]["value"] |= {"direction": None, "unsure": True}
        else:
            rejected.append(name)
    for name in doubled(accepted, said):
        del accepted[name]
        rejected.append(name)
    stated = market_stated(reading, kind, accepted)
    changing = act != "new"
    if changing and draft and draft["kind"] == kind:
        base = draft
    elif changing and not draft and started and started["kind"] == kind:
        # A change after a finished run tests the same terms again, changed.
        base = fresh(kind, started["question"], started["terms"])
    elif changing and (draft or started):
        # Another kind of task about the same assets (and period or trigger).
        source = draft or started
        carried = set(CARRIED[kind]) & set(CARRIED[source["kind"]])
        shared = {n: t for n, t in source["terms"].items() if n in carried}
        base = fresh(kind, question, shared)
    else:
        base = fresh(kind, question)
    terms = {n: t for n, t in base["terms"].items() if n not in reading.clear}
    terms |= accepted
    kept = (value(base, "market") or {}).get("kind")
    if kept == "spot" and "market" not in accepted:
        # Only the user's quoted market term replaces a stored spot: never a
        # clear, nor the field alone.
        terms["market"] = base["terms"]["market"]
    now = (terms.get("market") or {}).get("value", {}).get("kind")
    if stated and now != stated:
        # The required market field: spot in it or in the quoted term always
        # holds; a perp the field alone states never replaces a stored spot.
        if not (stated == "perp" and kept == "spot"):
            terms["market"] = {"value": {"kind": stated}, "source": "user"}
    if stated == "spot" and "market" in rejected:
        rejected.remove("market")
    # A change that did not match the user's words leaves the old value in doubt:
    # it needs an explicit confirmation of the recap before anything runs.
    for name in rejected:
        if name in terms:
            terms[name] = terms[name] | {"source": "disputed"}
    # A change that could not be kept still voids an earlier confirmation.
    new, changed = revised(base, terms, force=bool(rejected))
    if act == "defer" and (new["offered"] or new["confirmed"]):
        new, changed = postponed(new), True
    if base is not draft and draft:
        changed = True  # The previous open draft is replaced.
    return Outcome(new, act, changed=changed, rejected=rejected)


# The terms that only say which alert, order or search a message means.
NAMING = {
    "alert": frozenset({"symbols", "market"}),
    "tracking": frozenset({"symbols", "market"}),
    "news": frozenset({"search", "source"}),
}


def names_only(reading):
    """The reading states no term of its task beyond those naming which one: an
    asset or search words point at a task, they do not set one up. Terms of
    another kind of task are not part of it."""
    own = KINDS.get(reading.task, ())
    stated = {n for n in own if getattr(reading.terms, n) is not None}
    return not reading.clear and stated <= NAMING.get(reading.task, frozenset())


def names_other(reading, draft, said):
    """The reading names an asset or search words that the pending draft of the
    same kind does not hold, or that the user's words do not bear out, so it
    cannot be taken to mean that draft."""
    if reading.task in ("alert", "tracking"):
        symbols = reading.terms.symbols or ()
        if symbols and not verified("symbols", symbols, said):
            return True
        named = {ticker_key(s.ticker) for s in symbols}
        held = {ticker_key(s["ticker"]) for s in value(draft, "symbols") or ()}
        return bool(named and held and not named <= held)
    if reading.task == "news":
        term, held = reading.terms.search, value(draft, "search")
        if term and not verified("search", term, said):
            return True
        return bool(term and held and plain(term.query) != plain(held["query"]))
    return False


def ticker_key(ticker):
    return ticker.upper().removesuffix("-USD")


TASK_ID = re.compile(
    r"(?<![0-9A-Za-z-])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9A-Za-z-])",
    re.IGNORECASE,
)


def control_request(reading, said):
    """The control the latest message asks for, as checked filters, or None when it
    asks for none. An unchecked control comes back with `unread` set. Controls
    have no draft, so an answer naming which task (update) asks for one too."""
    if reading is None or reading.task != "control":
        return None
    if reading.act not in ("new", "update"):
        return None
    control = reading.terms.control
    if control is None or not located(control.quote, said):
        return {"unread": True}
    if control.count is not None and control.count not in figures(control.quote):
        return {"unread": True}
    targets = [t.lower() for t in control.targets]
    # Each id is a whole one the user wrote, never the middle of a longer token.
    written = {m.lower() for m in TASK_ID.findall(unicodedata.normalize("NFKC", said))}
    if any(t not in written for t in targets):
        return {"unread": True}
    symbols = reading.terms.symbols or ()
    if symbols and not verified("symbols", symbols, said):
        return {"unread": True}
    return dumped(control) | {
        "targets": targets,
        "tickers": [s.ticker for s in symbols],
    }


def market_stated(reading, kind, accepted):
    """The market type to store from the reading's required field, or None. A quoted
    perp term stands; a field or term of spot is spot."""
    if kind not in ("alert", "tracking"):
        return None
    term = (accepted.get("market") or {}).get("value", {}).get("kind")
    if "spot" in (reading.market, term):
        return "spot"
    if term == "perp":
        return None
    return "perp" if reading.market == "perp" else None


def news_mismatch(draft, action):
    """The terms of a proposed scheduled search that differ from the draft. A daily
    time is in the default zone: the user cannot state another one yet."""
    wrong = []
    search, source = value(draft, "search"), value(draft, "source")
    if plain(action.query or "") != plain(search["query"]):
        wrong.append("search")
    if action.source != source["name"]:
        wrong.append("source")
    cadence, daily = value(draft, "cadence"), value(draft, "daily")
    zone = (daily or {}).get("zone") or type(action).model_fields["zone"].default
    if daily and (action.dailyAt != daily["at"] or action.zone != zone):
        wrong.append("daily")
    if cadence and (
        action.dailyAt is not None or action.interval != cadence["seconds"]
    ):
        wrong.append("cadence")
    if action.symbol or action.side or action.threshold or action.usd:
        wrong.append("search")
    return list(dict.fromkeys(wrong))


def named(reading, *drafts):
    """The assets in play, by the names a user writes beside a quantity: ETH for
    ETH or ETH-USD, NVDA for xyz:NVDA."""
    tickers = [t.ticker for t in reading.terms.symbols or ()]
    for draft in drafts:
        tickers += [s["ticker"] for s in value(draft, "symbols") or ()]
    return frozenset(
        plain(t.rsplit(":", 1)[-1].removesuffix("-USD")) for t in tickers if t
    )


def postponed(draft):
    return draft | {"offered": None, "confirmed": None}


def missing(draft):
    terms = draft["terms"]
    gaps = [n for n in REQUIRED[draft["kind"]] if n not in terms]
    if draft["kind"] == "tracking":
        amount = value(draft, "amount")
        if amount and amount["unit"] == "contracts":
            gaps.append("amount")  # The base quantity per contract is the user's.
        if ("leverage" in terms) != ("margin" in terms):
            gaps.append("margin" if "leverage" in terms else "leverage")
        if detailed(draft):
            gaps += [n for n in ("lasts", "cadence") if n not in terms]
    if draft["kind"] == "news" and not {"cadence", "daily"} & terms.keys():
        gaps.append("schedule")
    if (value(draft, "trigger") or {}).get("unsure"):
        gaps.append("direction")
    if draft["kind"] == "strategy":
        entry, basis = value(draft, "entry"), value(draft, "basis")
        if entry and entry.get("pct") is not None and not basis:
            gaps.append("basis")
        if basis and basis["kind"] == "sma" and basis.get("include_today") is None:
            gaps.append("basis")
    return gaps


def detailed(draft):
    """A conditional order beyond a dollar amount: leverage, margin, a quantity or
    contracts, or reduce-only. The user states its expiry and cadence too; a plain
    dollar order may leave them to the approval card."""
    terms = draft["terms"]
    amount = value(draft, "amount") or {}
    return bool(
        {"leverage", "margin", "reduce"} & terms.keys()
        or amount.get("unit", "usd") != "usd"
    )


def blocked(draft):
    """Why a complete draft cannot run as the user stated it, or None."""
    if draft["kind"] == "news" and {"cadence", "daily"} <= draft["terms"].keys():
        return "news_schedule"
    if (value(draft, "market") or {}).get("kind") == "spot":
        symbols = value(draft, "symbols") or ()
        # Testnet orders are perps; a spot alert cannot watch a perp's mid. A
        # symbol not checked against Hyperliquid, or whose lookup failed, counts
        # as listed there.
        listed = any(
            ":" in s["ticker"] or s.get("listed", True) is not False for s in symbols
        )
        if draft["kind"] == "tracking" or listed:
            return "spot_market"
    if (value(draft, "market") or {}).get("kind") == "perp":
        symbols = value(draft, "symbols") or ()
        # A perp the user asked for is never watched on a stock quote, nor
        # created while Hyperliquid's listing could not be read.
        bare = [s.get("listed", True) for s in symbols if ":" not in s["ticker"]]
        if None in bare:
            return "market_lookup"
        if False in bare:
            return "perp_symbol"
    if draft["kind"] in ("alert", "tracking"):
        symbols, trigger = value(draft, "symbols"), value(draft, "trigger") or {}
        if symbols and len(symbols) > 1:
            return "one_symbol"
        if trigger.get("other_price"):
            return "other_price"
        if draft["kind"] == "tracking":
            if (value(draft, "reduce") or {}).get("only") and value(draft, "leverage"):
                return "reduce_leverage"
        return None
    if draft["kind"] != "strategy":
        return None
    window, hold = value(draft, "window"), value(draft, "hold")
    amount, capital = value(draft, "amount"), value(draft, "capital")
    basis, symbols = value(draft, "basis"), value(draft, "symbols")
    if symbols and len(symbols) > 1:
        return "one_symbol"
    if window and window["days"] < MIN_STRATEGY_DAYS:
        return "window_too_short"
    if hold and window and hold.get("to_end") and window["days"] > MAX_HOLD:
        return "hold_to_end_too_long"
    if amount and amount["unit"] != "usd":
        return "amount_unit"
    if basis and basis["kind"] == "last_buy":
        return "basis_unsupported"
    if amount and capital and Decimal(amount["value"]) > Decimal(capital["usd"]):
        return "amount_over_capital"
    return None


def needs_confirmation(draft):
    hold = value(draft, "hold") or {}
    return any(t["source"] != "user" for t in draft["terms"].values()) or bool(
        draft["kind"] == "strategy" and hold.get("to_end")
    )


def ready(draft, act):
    """A confirmation only counts for the version the server recapped. New or
    changed terms all in the user's own words need none."""
    confirmed = bool(draft) and draft["confirmed"] == draft["version"]
    return bool(
        draft
        and draft["state"] == "open"
        and act in START
        and not missing(draft)
        and not blocked(draft)
        and (confirmed or (act != "confirm" and not needs_confirmation(draft)))
    )


def offer(draft, terms: Terms):
    """Fill missing terms with the assistant's suggestion. Returns the new draft
    and the names of terms that would replace the user's own."""
    current = dict(draft["terms"])
    conflicts = []
    for name in TERMS:
        term = getattr(terms, name)
        if term is None:
            continue
        proposed = dumped(term)
        held = current.get(name)
        if held and held["source"] == "user":
            if same(name, held["value"], proposed):
                continue
            basis = held["value"]
            if not (
                name == "basis"
                and basis["kind"] == "sma"
                and basis.get("include_today") is None
                and proposed.get("kind") == "sma"
                and proposed.get("sessions") == basis["sessions"]
            ):
                conflicts.append(name)
                continue
        current[name] = {"value": proposed, "source": "offer"}
    new, _ = revised(draft, current)
    return new, conflicts


def same(name, held, proposed):
    def bare(v):
        if isinstance(v, list):
            return [bare(x) for x in v]
        return {k: x for k, x in v.items() if k != "quote"}

    return bare(held) == bare(proposed)


def ticker(symbol):
    """BTC and BTC-USD are the same asset; GOOG and GOOGL, or NVDA and xyz:NVDA,
    are not."""
    symbol = str(symbol).strip().upper()
    base = symbol.removesuffix("-USD")
    return base if base in CRYPTO else symbol


def hold_sessions(draft):
    hold = value(draft, "hold")
    return value(draft, "window")["days"] if hold.get("to_end") else hold["sessions"]


def plan_mismatch(draft, plan):
    """Terms where the proposed backtest differs from the draft."""
    from app.experiments.proposal import SimpleMean

    wrong = []
    symbols, window = value(draft, "symbols"), value(draft, "window")
    side, entry = value(draft, "side"), value(draft, "entry")
    basis = value(draft, "basis")
    if ticker(plan.symbol) != ticker(symbols[0]["ticker"]):
        wrong.append("symbols")
    if plan.days != window["days"]:
        wrong.append("window")
    if plan.hold != hold_sessions(draft):
        wrong.append("hold")
    if Decimal(str(plan.capital)) != Decimal(value(draft, "capital")["usd"]):
        wrong.append("capital")
    if Decimal(str(plan.amount)) != Decimal(value(draft, "amount")["value"]):
        wrong.append("amount")
    if plan.side != side["side"]:
        wrong.append("side")
    if entry.get("pct") is not None and (
        plan.mode != "dsl" or Decimal(str(plan.pct)) != Decimal(entry["pct"])
    ):
        wrong.append("entry")
    elif entry.get("direction") and plan.mode == "dsl":
        if plan.direction != entry["direction"]:
            wrong.append("entry")
    if basis and entry.get("pct") is not None:
        if basis["kind"] == "sma":
            mean = plan.basis if isinstance(plan.basis, SimpleMean) else None
            if not mean or (mean.sessions, mean.include_today) != (
                basis["sessions"],
                basis["include_today"],
            ):
                wrong.append("basis")
        elif plan.basis != BASES[basis["kind"]]:
            wrong.append("basis")
    return wrong


def idea_mismatch(draft, idea):
    wrong = []
    asked = {ticker(s["ticker"]) for s in value(draft, "symbols")}
    benchmark = (value(draft, "benchmark") or {}).get("ticker")
    allowed = asked | ({ticker(benchmark)} if benchmark else set())
    proposed = {ticker(s) for s in idea.symbols}
    # A benchmark the user named is part of the check, not an optional extra.
    if proposed != allowed:
        wrong.append("symbols")
    if idea.days != value(draft, "window")["days"]:
        wrong.append("window")
    return wrong


def alert_mismatch(draft, action):
    """Terms where a proposed price alert (one that only notifies) differs from the
    draft. A direction, expiry or cadence the user left open is the model's."""
    wrong = []
    symbol = value(draft, "symbols")[0]["ticker"]
    trigger = value(draft, "trigger")
    if ticker(action.symbol) != ticker(symbol):
        wrong.append("symbols")
    if (
        action.basis != trigger.get("basis", "price")
        or action.threshold is None
        or Decimal(str(action.threshold)) != Decimal(str(trigger["price"]))
        or (trigger.get("direction") and action.direction != trigger["direction"])
    ):
        wrong.append("trigger")
    if action.side or action.usd or action.quantity or action.leverage:
        wrong.append("trade")
    lasts, cadence = value(draft, "lasts"), value(draft, "cadence")
    if lasts and action.lasts != lasts["period"]:
        wrong.append("lasts")
    if cadence and action.interval != cadence["seconds"]:
        wrong.append("cadence")
    return wrong


def public(draft):
    """What the main model sees: terms without the user's quotes."""
    if not draft or draft["state"] not in ("open", "started"):
        return None

    def bare(entry):
        v = entry["value"]
        v = (
            [{k: x for k, x in s.items() if k != "quote"} for s in v]
            if isinstance(v, list)
            else {k: x for k, x in v.items() if k != "quote"}
        )
        return (
            v | {"suggested": True}
            if entry["source"] != "user" and isinstance(v, dict)
            else v
        )

    shown = {
        "kind": draft["kind"],
        "state": draft["state"],
        "version": draft["version"],
        "terms": {n: bare(t) for n, t in draft["terms"].items()},
    }
    if draft["state"] == "open":
        shown["missing"] = missing(draft)
        shown["awaitingConfirmation"] = draft["offered"] == draft["version"]
        if reason := blocked(draft):
            shown["blocked"] = reason
    return shown
