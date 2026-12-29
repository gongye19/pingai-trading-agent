"""Lengths of time as written: "过去三个月", "last 45 days", "两年".

It never decides whether a message chooses, confirms or declines a window; the
task reading does (interpreter, task_state), and task_state uses LENGTH only to
check that a quoted window states its number of days. follow_up still uses
intervals() to parse symbol swaps until those move to the task reading (INT-02 S3).
"""

import re

WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()
NUMERALS = "零一二三四五六七八九十"
LENGTH = re.compile(
    rf"(?<![\d.两百半{NUMERALS}])"
    rf"(\d{{1,4}}|[两{NUMERALS}]{{1,3}}|\b(?:{'|'.join(WORDS)}|an?)\b)"
    r"\s*[-个]?\s*(天|日|周|星期|月|季度|年|days?\b|d\b|weeks?\b|w\b|"
    r"months?\b|quarters?\b|years?\b)",
    re.I,
)
FACTORS = {
    "周": 7,
    "星期": 7,
    "week": 7,
    "w": 7,
    "月": 30,
    "month": 30,
    "季度": 90,
    "quarter": 90,
    "年": 365,
    "year": 365,
}
# Time spent holding a position, cadence and indicator inputs are not lookbacks.
RULE_BEFORE = re.compile(
    r"(?:持有|持仓|持股|每隔?|间隔|频率|调仓周期|"
    r"\bhold(?:ing)?(?:\s+(?:period|it))?|\bevery|\binterval)\s*"
    r"(?:期|时间)?\s*(?:设为|为|是|=|:|：|for|of|is)?\s*(?:至少|最多)?\s*$",
    re.I,
)
RULE_AFTER = re.compile(
    r"\s*(?:(?:的\s*)?(?:均线|(?:收盘)?均价|移动平均|平均(?:价|收盘价))|一次|调仓|持有期|后卖出|"
    # Up to two describing words may come first: "20-day simple moving average".
    r"(?:[a-z]+\s+){0,2}?(?:moving average|holding|interval|SMA|EMA)\b)",
    re.I,
)
# A comparison bar is a rule input, not a lookback: "比前一天跌4%", "上一日",
# "比3天前", "a day ago", "than 2 days earlier". "前30天" alone stays a window.
PREVIOUS = re.compile(r"(?:前|上)\s*$")
# The day a trade happens is a point in time, not a length: "下一天开盘买", "第二天",
# "三天后卖出" as "之后". "最后30天" stays a window.
LATER = re.compile(r"(?:第|下|(?<!最)后)\s*$")
COMPARED = re.compile(
    r"(?:比|较|相比|相较|对比|相对于?|\bthan|\bvs\.?|\bversus)\s*(?:the\s+)?$", re.I
)
AGO = re.compile(r"\s*(?:前|之前|以前|\b(?:ago|before|earlier)\b)", re.I)


def number(text):
    if text.isdecimal():
        return int(text)
    if text in ("a", "an"):
        return 1
    if text in WORDS:
        return WORDS.index(text)
    text = text.replace("两", "二")
    if len(text) == 1:
        return NUMERALS.index(text)
    tens, ten, ones = text.partition("十")
    if ten and len(tens) <= 1 and len(ones) <= 1 and ones != "十":
        return NUMERALS.index(tens or "一") * 10 + NUMERALS.index(ones or "零")
    return 0


def compared(before, after, count, unit):
    """The previous day, or N days ago after a comparison word."""
    if unit.lower().removesuffix("s") not in ("天", "日", "day", "d"):
        return False
    ago = AGO.match(after)
    if count == 1 and (PREVIOUS.search(before) or ago):
        return True
    return bool(ago and COMPARED.search(before))


def intervals(text):
    days = set()
    for match in LENGTH.finditer(text):
        before, after = text[: match.start()], text[match.end() :]
        if RULE_BEFORE.search(before) or RULE_AFTER.match(after):
            continue
        if LATER.search(before):
            continue
        count, unit = match.groups()
        count = number(count.lower())
        # “最后一天” is an endpoint. “最后30天” still selects a window.
        if count == 1 and unit in ("天", "日") and before.rstrip().endswith("最后"):
            continue
        if compared(before, after, count, unit):
            continue
        days.add(count * FACTORS.get(unit.lower().removesuffix("s"), 1))
    return days


def duration_only(question):
    """A reply that only names a duration for the preceding question."""
    question = question.strip()
    return bool(
        re.fullmatch(
            r"(?:选|用|按|改为|改成|近|过去|最近|最后|验证|开始|这个想法|这个区间|"
            r"现在|请|就|来|吧|的|内|时间|天数|"
            r"the|last|past|use|please|go ahead|[，,。.!！\s])*",
            LENGTH.sub("", question),
            re.I,
        )
    )
