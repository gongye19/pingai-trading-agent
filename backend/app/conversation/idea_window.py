"""Verify the proposed lookback against user choices, never assistant suggestions."""

import re

HOLDING = re.compile(
    r"(?:持有|持仓|\bhold(?:ing)?(?:\s+period)?)\s*"
    r"(?:期|时间)?\s*(?:为|是|:|：|for|of|is)?\s*"
    r"[\d一二两三四五六七八九十百半]+\s*个?(?:天|日|周|月|年|days?|weeks?|months?|years?)",
    re.I,
)
CORRECTION = re.compile(
    r"改成|改为|换成|换为|更正为|\b(?:change|switch)(?: it)? to\b", re.I
)
WAIT = re.compile(
    r"等我|等一下|稍后|暂停|暂缓|取消验证|先(?:确认|讨论|澄清|问)|"
    r"怎么定义|如何定义|合适吗|可以吗|好吗|是否合适|建议用|"
    r"\b(?:should (?:we|i)|how (?:to|do we) define|clarify first)\b|"
    r"(?:别|不(?:用|要|必)?|勿|无需)\s*(?:先|再|用|按|选|开始|马上|现在|执行|做|跑|验证|默认)|"
    r"\b(?:wait|hold off|not yet|do not|don['’]t|no default)\b",
    re.I,
)
WINDOW = re.compile(
    r"[\d一二两三四五六七八九十百半上本去]\s*个?(?:天|日|周|星期|月|季|年)"
    r"|今(?:周|月|年)|\b(?:days?|weeks?|months?|quarters?|years?|ytd)\b",
    re.I,
)
DEFAULT = re.compile(
    r"默认|\bdefault\b|你(?:来)?(?:决定|定|选)|你看着办|\byou (?:choose|decide)\b",
    re.I,
)
LENGTH = re.compile(
    r"(?<![\d.一二两三四五六七八九十百零])"
    r"([0-9]{1,4}|[一二两三四五六七八九十])\s*[-个 ]?"
    r"(天|日|周|星期|days?\b|d\b|weeks?\b)",
    re.I,
)


def selected(text):
    """A correction replaces the original interval, even within the same turn."""
    return CORRECTION.split(HOLDING.sub(" ", text))[-1].strip()


def chosen_window(deps, days: int, quote: str) -> bool:
    question = selected(deps.question)
    if not question or WAIT.search(question):
        return False
    if len(LENGTH.findall(question)) > 1 and re.search(
        r"还是|或者|\bor\b", question, re.I
    ):
        return False
    quote = quote.strip()
    if quote and quote not in question:
        # Reject a stale quote even if it really occurred in the original question.
        if (
            quote in deps.question
            or WINDOW.search(question)
            or LENGTH.search(question)
            or DEFAULT.search(question)
        ):
            return False
        prior = next(
            (
                q
                for text in reversed(deps.prior_questions)
                if WINDOW.search(q := selected(text))
                or DEFAULT.search(q)
                or LENGTH.search(q)
                or WAIT.search(q)
            ),
            "",
        )
        if quote not in prior or WAIT.search(prior):
            return False
    choice = quote or question
    lengths = set()
    for count, unit in LENGTH.findall(choice):
        n = (
            int(count)
            if count.isdecimal()
            else "零一二三四五六七八九十".index(count.replace("两", "二"))
        )
        lengths.add(n * (7 if unit.lower() in {"week", "weeks", "周", "星期"} else 1))
    if lengths:
        return lengths == {days}
    if DEFAULT.search(choice):
        return days == 30
    if WINDOW.search(choice):
        return True
    # Bare acknowledgements only accept the proposed default, never arbitrary days.
    return bool(
        deps.prior_questions
        and days == 30
        and quote == question
        and re.fullmatch(
            r"(?:好[的啊]?|行|可以|确认|同意|是的?|ok(?:ay)?|yes|sure)[。.!！]?",
            quote,
            re.I,
        )
    )
