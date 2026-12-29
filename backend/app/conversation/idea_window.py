"""Only a chosen lookback can start an Idea or a strategy backtest."""

import re

CORRECTION = re.compile(
    r"改成|改为|换成|换为|更正为|\b(?:change|switch)(?: it)? to\b", re.I
)
# A cited interval is not permission to run. Apply this also to a suggested
# interval in a prior reply so an example cannot become a confirmed choice.
REFERENCE = re.compile(
    r"举例|例子|示例|比如|例如|比方|假设用|假如用|仅供参考|"
    r"上次|上回|上一次|上轮|上一轮|之前用|以前用|先前用|曾经用|原来用|"
    r"\b(?:examples?|e\.g\.|for instance|illustration|hypothetical|"
    r"last time|previously|used to|used (?:the |a )?(?:last |past )?\d+|"
    r"(?:last|prior|previous|earlier) (?:run|test|backtest|window|experiment))\b",
    re.I,
)
DEFER = re.compile(
    r"(?:还|暂时|尚)?(?:没(?:有)?|未)(?:想好|决定|选|定|确定|确认|敲定)|"
    r"(?:不|别|勿|无需)(?:要|用|必|想)?(?:再|现在|立即|马上|先)?"
    r"(?:启动|开始|运行|执行|建任务|开跑|提交|回测|验证|跑|做)|"
    r"推迟|延后|暂不|以后再|之后再|待定|待确认|待选|等(?:我|待)|先等等|先不|"
    r"\b(?:undecided|unconfirmed|unsure|pending|tbd|later|defer|postpone|"
    r"not (?:yet|now|chosen|decided|confirmed|selected|sure|ready|settled)|"
    r"(?:haven|hasn|isn|wasn)['’]t|no (?:window|period|decision)|"
    r"hold off|wait|pause|don['’]t (?:start|run)|do not (?:start|run))\b",
    re.I,
)
WAIT = re.compile(
    r"等我|等一下|稍后|暂停|暂缓|取消验证|先(?:确认|讨论|澄清|问)|"
    r"怎么定义|如何定义|合适吗|可以吗|好吗|是否合适|建议用|推荐用|"
    r"(?:天|周|月|年)(?:合适|够|行|可以)?吗|"
    r"\b(?:should (?:we|i)|how (?:to|do we) define|clarify first)\b|"
    r"(?:别|不(?:用|要|必)?|勿|无需)\s*"
    r"(?:先|再|用|按|选|开始|马上|现在|执行|做|跑|验证|默认|回测|改|换)|"
    r"\b(?:wait|hold off|not yet|do not|don['’]t|no default)\b",
    re.I,
)
OFFER = re.compile(
    r"建议|推荐|默认|可以吗|好吗|是否用|要不要|确认吗|(?:天|周|月|年)如何|"
    r"(?:验证|回测|区间|窗口|使用)[^。！？\n]{0,48}吗|"
    r"\b(?:recommend|suggest|propose|default|shall we|how about|would you like)\b",
    re.I,
)
# A direct invitation to start a named backtest on confirmation. Keep the
# action attached to the invitation, not to a duration elsewhere in the reply.
START_OFFER = re.compile(
    r'请回复\s*[“「"]?确认[”」"]?\s*[，,]\s*我(?:就|会|将)?'
    r"(?:按(?:以上|上述|这个)(?:方式|方案|规则))?(?:立即|直接)?"
    r"(?:启动|开始)\s*(?:过去|近)?\s*\d+\s*天的?回测"
)
CONFIRM = re.compile(
    r"(?:好[的啊]?|行|可以|确认|同意|是的?|"
    r"(?:好[的啊]?[，, ]*)?就?(?:按|用|采用)(?:你的?)?(?:默认|建议|推荐|这个)"
    r"的?(?:区间|时间|时长|窗口)?(?:来|跑|回测|验证)?吧?|"
    r"ok(?:ay)?|yes(?:,? (?:please|go ahead))?|sure|confirm(?:ed)?|go ahead|"
    r"use (?:the |your )?(?:default|suggested|recommended)(?: window| period)?)"
    r"[。.!！]?",
    re.I,
)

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
ALTERNATIVES = re.compile(
    r"[\d两一二三四五六七八九十]\s*(?:或|到|至|[-~/]\s*\d)|还是|或者|\bor\b", re.I
)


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


# A stand-alone exclusion of live execution is not a choice between
# historical windows. Exclude only that clause in the lookback validator.
# The model, the approval checks and the saved request see the original text.
LIVE_EXCLUSION = re.compile(
    r"\b(?:do not|don['’]t|no)\s+(?:live\s+)?"
    r"(?:publish|publication|orders?|trad(?:e|ing))"
    r"(?:\s+(?:or|and)\s+(?:live\s+)?(?:publish|publication|orders?|trad(?:e|ing)))?"
    r"(?=\s*(?:[.!;]|$))",
    re.I,
)


# Use the same exit semantics for the recap and the early-sale check.
NO_SALE = re.compile(
    r"不卖|(?:持有|持仓)(?:到|至)(?:今天|现在|今|(?:回测)?期末|回测结束|最后|结束)|"
    r"(?<!不)(?<!不要)(?<!不想)(?<!别)(?:一直|始终|全程)持有(?!\s*(?:到|至|[0-9]))|"
    r"\bhold(?:ing)? (?:indefinitely|(?:until|through|to) (?:now|today|the end))\b",
    re.I,
)


def selecting_basis(history, question):
    """A short answer to the last price-basis question supplies no new window."""
    if len(history) < 2:
        return False
    request, _ = history[-2]
    terms, prompt = history[-1]
    return bool(
        NO_SALE.search(terms)
        and re.search(r"回测|测试|策略|实验", request)
        and len(intervals(request)) == 1
        and not prompt.lstrip().startswith("{")
        and re.search(r"基准|从哪|算起|相对|参考价", prompt)
        and re.search(r"[?？]", prompt)
        and re.fullmatch(
            r"(?:按|相对|相比|以|用|选)?\s*(?:前收(?:盘价?)?|"
            r"(?:前|上)(?:一|个|一个)?(?:交易)?[日天]收盘价?|"
            r"当[日天]开盘价?|上(?:一)?次买入价)(?:为基准)?[。.!！]?",
            question.strip(),
        )
    )


def holding_history(history):
    """Only a directly adjacent basis selection may bridge the exit and recap."""
    if history and selecting_basis(history[:-1], history[-1][0]):
        return history[:-1]
    return history


def confirmed_hold(deps, days, source):
    """A final hold question can be separate from the stated backtest window.

    Require both the user's choice and a matching recap. Only the immediately
    preceding no-sale clarification and optional basis choice can connect them.
    """
    if not source or not deps.history:
        return ""
    recent = [q for q, _ in holding_history(deps.history)[-2:]]
    if not NO_SALE.search(recent[-1]):
        return ""
    # The invitation may precede the terms ("确认这样回测吗：…？").
    # Require one question and the same period independently in both turns.
    recap = (
        re.search(r"[？?]", source)
        and re.search(r"确认[^。！？?\n]{0,20}回测", source)
        and (
            NO_SALE.search(source)
            or re.search(r"持有[^。！？?\n]{0,24}(?:到|至)期末", source)
        )
    )
    if not re.search(r"回测|窗口|区间", source):
        return ""
    if not recap and not re.search(
        r"确认后(?:我|我们)?(?:就|会|将)?(?:立即|直接)?(?:开始|启动|进行|跑)(?:回测|实验)|"
        r"(?:确认用|确认按|是否确认)[^。！？\n]{0,60}(?:持有|不卖)[^。！？\n]{0,40}[吗？?]",
        source,
    ):
        return ""
    if not recap and not (NO_SALE.search(source) or "持有期" in source):
        return ""
    if not intervals(recent[-1]) and len(recent) > 1:
        question = recent[0]
    else:
        question = recent[-1]
    if not re.search(r"回测|测试|策略|实验", question):
        return ""
    if any(rule.search(question) for rule in (REFERENCE, DEFER, WAIT, ALTERNATIVES)):
        return ""
    return question if intervals(question) == {days} else ""


def chosen_window(deps, days: int, quote: str, *, hold_to_end=False) -> bool:
    """A quote is supporting evidence, never a way to select part of a request."""
    if re.search(
        r"(?:别|不(?:要|用)?|勿)\s*(?:改|换)|\bnot (?:change|switch)\b",
        deps.question,
        re.I,
    ):
        return False
    if DEFER.search(deps.question):
        return False
    question = CORRECTION.split(deps.question)[-1].strip()
    if REFERENCE.search(question):
        # An explicit new selection can supersede a prior example in the same turn.
        current = re.split(
            r"(?:这次|本次|现在)(?:明确)?(?:选择?|用|按)|"
            r"\b(?:this time|now)[, ]+(?:use|choose|select)\b",
            question,
            flags=re.I,
        )
        if len(current) != 2 or REFERENCE.search(current[-1]):
            return False
        question = current[-1].strip()
    question = LIVE_EXCLUSION.sub("", question)
    if not question or WAIT.search(question):
        return False
    source = question
    choices = question
    confirmed = ""
    quote = quote.strip()
    if CONFIRM.fullmatch(question):
        source = getattr(deps, "window_offer", "")
        if hold_to_end:
            if len(re.findall(r"[？?]+", source)) > 1:
                return False
            history = holding_history(deps.history)
            latest = history[-1][0] if history else ""
            if NO_SALE.search(latest) and (
                DEFER.search(latest)
                or WAIT.search(latest)
                or re.search(r"别|取消|暂缓|先不|只讨论|不(?:想|要|用|回测)", latest)
            ):
                return False
            confirmed = confirmed_hold(deps, days, source)
        # A recommendation elsewhere in a report cannot authorize its past period.
        sentences = re.split(r"[。！？!?\n]|\.\s+", source)
        direct = any(
            START_OFFER.fullmatch(s.strip().replace("**", ""))
            and intervals(s) == {days}
            for s in sentences
        )
        if (
            source.lstrip().startswith("{")
            or REFERENCE.search(source)
            or DEFER.search(source)
            or not (
                confirmed
                or direct
                or any(OFFER.search(s) and intervals(s) == {days} for s in sentences)
            )
            or re.search(r"不(?:建议|推荐)|\b(?:not|don't)\b", source, re.I)
        ):
            return False
        choices = source
        if confirmed and not direct:
            # Hyphens inside a single ISO date are not “30-90 days”.
            choices = re.sub(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", "DATE", source)
        elif direct:
            # A separate caveat can contain “or”. Still check every duration
            # and suggestion, including alternatives outside the invitation.
            choices = "。".join(
                s for s in sentences if LENGTH.search(s) or OFFER.search(s)
            )
        if quote in question:
            quote = ""
    elif quote and quote in deps.question:
        quote = LIVE_EXCLUSION.sub("", CORRECTION.split(quote)[-1]).strip()
        if not quote:
            return False
    if ALTERNATIVES.search(choices) or intervals(source) != {days}:
        return False
    if confirmed and quote:
        compact = re.sub(r"\s+", "", quote)
        return intervals(quote) == {days} and any(
            compact in re.sub(r"\s+", "", text) for text in (source, confirmed)
        )
    return not quote or (quote in source and intervals(quote) == {days})


def duration_only(question):
    """A reply that only confirms or names a duration for the preceding question."""
    question = question.strip()
    return bool(
        CONFIRM.fullmatch(question)
        or re.fullmatch(
            r"(?:选|用|按|改为|改成|近|过去|最近|最后|验证|开始|这个想法|这个区间|"
            r"现在|请|就|来|吧|的|内|时间|天数|"
            r"the|last|past|use|please|go ahead|[，,。.!！\s])*",
            LENGTH.sub("", question),
            re.I,
        )
    )


def original_question(deps):
    """For a duration-only reply keep the user's preceding hypothesis."""
    if deps.prior_questions and duration_only(deps.question):
        return deps.prior_questions[-1]
    return deps.question
