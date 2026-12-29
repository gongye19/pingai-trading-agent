"""Rules for a pending idea check or strategy backtest. No database, no model.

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
# lower case). Dollars are the only unit an amount in usd or the capital may name;
# shares, contracts, percent or another currency beside the same number conflict.
AFTER = (
    ("usd", re.compile(r"\$|美元|美金|usdc?|dollars?|bucks")),
    (
        "other",
        re.compile(
            r"[%€£¥]|股|张|手|份|枚|个币|欧元|英镑|日元|人民币|港[币元]|元|"
            r"percent|shares?|contracts?|lots?|units?|coins?|eur|gbp|jpy|cny|rmb|hkd"
        ),
    ),
)
BEFORE = (
    ("usd", re.compile(r"(?:\$|usdc?|美元|美金)$")),
    ("other", re.compile(r"(?:[€£¥]|百分之|eur|gbp|jpy|cny|rmb|hkd|人民币|港[币元])$")),
)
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


def units(number, quote, said):
    """The units the user wrote beside this number, wherever the quote stands."""
    q, s = plain(quote), plain(said)
    found = set()
    for start in places(quote, said):
        for i, j, value in tokens(q):
            if value != number:
                continue
            for kind, pattern in AFTER:
                if pattern.match(s, start + j):
                    found.add(kind)
            for kind, pattern in BEFORE:
                if pattern.search(s, 0, start + i):
                    found.add(kind)
    return found


def verified(name, term, said):
    """The quote is in the user's words and states the term's numbers."""
    if name == "symbols":
        return all(verified("symbol", t, said) for t in term)
    if not located(term.quote, said):
        return False
    quote = unicodedata.normalize("NFKC", term.quote)
    numbers = figures(quote)
    if name == "window":
        return term.days in durations(quote)
    if name == "entry":
        return term.pct is None or term.pct in numbers
    if name == "basis":
        return term.sessions is None or term.sessions in numbers
    if name == "hold":
        return term.to_end or term.sessions in numbers | durations(quote)
    # Where the same number is written with two kinds of unit, nothing is guessed.
    if name == "capital":
        return term.usd in numbers and "other" not in units(term.usd, quote, said)
    if name == "amount":
        if term.value not in numbers:
            return False
        beside = units(term.value, quote, said)
        return ("other" if term.unit == "usd" else "usd") not in beside
    return True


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
    for name in sorted(changes, key=TERMS.index):
        term = getattr(reading.terms, name)
        if verified(name, term, said):
            accepted[name] = {"value": dumped(term), "source": "user"}
        else:
            rejected.append(name)
    changing = act != "new"
    if changing and draft and draft["kind"] == kind:
        base = draft
    elif changing and not draft and started and started["kind"] == kind:
        # A change after a finished run tests the same terms again, changed.
        base = fresh(kind, started["question"], started["terms"])
    elif changing and (draft or started):
        # Another kind of task about the same assets and period.
        source = (draft or started)["terms"]
        shared = {n: source[n] for n in ("symbols", "window") if n in source}
        base = fresh(kind, question, shared)
    else:
        base = fresh(kind, question)
    terms = {n: t for n, t in base["terms"].items() if n not in reading.clear}
    terms |= accepted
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


def postponed(draft):
    return draft | {"offered": None, "confirmed": None}


def missing(draft):
    terms = draft["terms"]
    gaps = [n for n in REQUIRED[draft["kind"]] if n not in terms]
    if draft["kind"] == "strategy":
        entry, basis = value(draft, "entry"), value(draft, "basis")
        if entry and entry.get("pct") is not None and not basis:
            gaps.append("basis")
        if basis and basis["kind"] == "sma" and basis.get("include_today") is None:
            gaps.append("basis")
    return gaps


def blocked(draft):
    """Why a complete draft cannot run as the user stated it, or None."""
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
