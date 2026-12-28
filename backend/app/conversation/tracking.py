"""Conditional orders keep their own terms until the user has stated every one.

The model decides whether a message asks for one and calls ask_details with the
terms the user stated; the server works out what is missing and asks only that.
Terms are read from the user's own words in this session only to compare them with
the tool proposal. Never build an order from chat and never fill a gap with a
default or the leverage. The Testnet mid may only set a direction the user left
unstated; it never overrides a stated one. Quoted text is never the user's request.
"""

import re
from decimal import Decimal, InvalidOperation

from app.contracts import (
    _NEGATED_ORDER,
    conditional_order,
    notification_only,
    reduce_only,
)
from app.market import markets

# 张 counts both contracts and review cards. Exclude only the card classifier
# from the quantity check. Keep the original message for the intent check.
CONTRACT_UNIT = (
    r"[张張](?!\s*(?:Hyperliquid\s+)?(?:Testnet\s*)?"
    r"(?:带单|帶單)?(?:跟踪|跟蹤)?(?:审批|審批|复核|覆核)卡)"
)
EXTENDED = re.compile(
    rf"杠杆|槓桿|倍|逐仓|全仓|逐倉|全倉|合约|合約|{CONTRACT_UNIT}|数量|數量|减仓|減倉|平空|平多|"
    r"\d\s*[xX×]|\b(?:leverage\w*|contracts?|lots?|quantity|units?|"
    r"isolated|cross margin|reduce[- ]?only)\b",
    re.I,
)
RESEARCH = re.compile(r"回测|回測|历史验证|模拟|\b(?:backtest\w*|simulate)\b", re.I)
# "先不回测", "don't backtest": a declined backtest is not a backtest request.
NO_RESEARCH = re.compile(
    r"(?:不|别|勿|无需|无须|暂不|先不|跳过)\s*(?:要|用|必|需要|想)?\s*(?:做|进行|跑)?\s*"
    r"(?:回测|回測|历史验证|模拟)|"
    r"\b(?:no|skip\w*|without|don['’]?t|do not|not)\b(?:\s+\w+){0,2}?\s+"
    r"(?:backtest\w*|simulat\w*)",
    re.I,
)
ZH = "请确认这笔条件单"
EN = "Please confirm this conditional order"
# A clarification stays open for a short exchange in the same session only.
TURNS = 3
# A repeated rule ("每跌3%就买一张", "buy one for every 3% drop") or a strategy the
# user asks to build is a Strategy for the model to clarify, never one tracked order.
REPEAT = re.compile(
    r"每\s*(?:隔|次|当|一次|回|天|日)?\s*(?:下跌|跌|上涨|涨|漲|回撤|回调|下挫|反弹|升|降|"
    r"\d+(?:\.\d+)?\s*%|百分之)|每当|逢\s*(?:跌|涨|低|高)|"
    r"\b(?:every|each)\s+(?:time\b|\d+(?:\.\d+)?\s*(?:%|percent\b|pct\b)|"
    r"(?:drop|fall|dip|decline|rise|gain)s?\b)|\bwhenever\b",
    re.I,
)
BUILD = re.compile(
    r"(?:创建|新建|建立|设计|制定|搭建|生成|(?:建|写|做|弄|搞|设)(?:一个|一套|个|套))"
    r"[^，。,.;；!！?？\n]{0,10}?策略|"
    r"\b(?:create|build|make|set up|design|write)\b[^,.;!?\n]{0,24}?"
    r"\bstrateg(?:y|ies)\b",
    re.I,
)
TRADE = re.compile(
    r"买|買|卖|賣|下单|开仓|開倉|加仓|加倉|做多|做空|开多|开空|"
    r"\b(?:buy|sell|long|short|order)\b",
    re.I,
)

NUM = r"(\d+(?:\.\d+)?)"
CN = "零一二两三四五六七八九十"
WORD = rf"(\d+|[{CN}]{{1,3}})"
BUY = re.compile(r"买|買|做多|开多|開多|\b(?:buy|long)\b", re.I)
SELL = re.compile(r"卖|賣|做空|开空|開空|\b(?:sell|short)\b", re.I)
NOT_BELOW = re.compile(r"不低于|不低於|大于等于|大於等於|≥|>=|\bat or above\b", re.I)
NOT_ABOVE = re.compile(r"不高于|不高於|小于等于|小於等於|≤|<=|\bat or below\b", re.I)
ABOVE = re.compile(
    r"高于|高於|以上|突破|上穿|上破|站上|涨到|涨至|涨上|涨过|漲到|漲至|升到|升至|"
    r"(?<![<≤])>|\b(?:above|rises? (?:to|above)|cross(?:es)? above|breaks? above)\b",
    re.I,
)
BELOW = re.compile(
    r"低于|低於|以下|跌破|下穿|下破|跌到|跌至|跌下|跌过|降到|降至|"
    r"(?<![>≥])<|\b(?:below|falls? (?:to|below)|drops? (?:to|below)|"
    r"cross(?:es)? below|breaks? below)\b",
    re.I,
)
OTHER_PRICE = re.compile(
    r"标记价|標記價|最新价|最新成交|成交价|收盘价|纳斯达克|美股|"
    r"\b(?:mark price|last price|close price|nasdaq)\b",
    re.I,
)
LEVEL = re.compile(
    r"(?:到|至|高于|低于|高於|低於|以上|以下|突破|跌破|上穿|下穿|上破|下破|站上|满|超过|"
    r"(?:涨|跌|升|降|漲)(?:上|下|过|過|穿)|"
    r"不低于|不高于|大于等于|小于等于|≥|≤|>=|<=|[<>]|\b(?:above|below|reach(?:es)?|"
    r"hits?|cross(?:es)?|at)\b)\s*(?:或(?:高于|低于|以上|以下))?\s*[$￥]?\s*"
    rf"{NUM}(?!\s*(?:倍|[xX×]|秒|分|小时|天|张|張|个|%|\d))"
    rf"|{NUM}\s*(?:美元|美金|刀|USDC?|U)?\s*(?:的?时候?|之时|或?以上|或?以下)",
    re.I,
)
MONEY = re.compile(rf"[$]\s*{NUM}|{NUM}\s*(?:美元|美金|刀|USDC?|U\b)", re.I)
LEVERAGE = re.compile(rf"{WORD}\s*(?:倍|[xX×](?![A-Za-z0-9]))")
ISOLATED = re.compile(r"逐仓|逐倉|\bisolated\b", re.I)
CROSS = re.compile(r"全仓|全倉|\bcross(?:[ -]margin)?\b", re.I)
CONTRACTS = re.compile(rf"{WORD}\s*{CONTRACT_UNIT}|\b(\d+)\s*contracts?\b", re.I)
INTERVAL = re.compile(
    rf"每\s*{WORD}?\s*(秒|分钟|分鐘|分|小时|小時)|"
    r"\bevery\s+(\d+)?\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b",
    re.I,
)
LASTS = (
    ("today", re.compile(r"今天|今日|当天|當天|\btoday\b", re.I)),
    (
        "24h",
        re.compile(r"24\s*(?:小时|小時|h\b|hours?)|一天|1\s*天|\bone day\b", re.I),
    ),
    (
        "7d",
        re.compile(r"7\s*天|七天|一周|一週|1\s*周|7d\b|\b(?:7 days|one week)\b", re.I),
    ),
    (
        "30d",
        re.compile(
            r"30\s*天|三十天|一个月|一個月|30d\b|\b(?:30 days|one month)\b", re.I
        ),
    ),
)
# Closing or reducing only, versus explicitly opening a position. A negated
# reduce-only is an explicit open, never a reduce.
NOT_REDUCE = re.compile(
    r"不(?:要|是)?(?:只|仅|僅)?减仓|非(?:只|仅)?减仓|\bnot reduce[- ]?only\b", re.I
)
REDUCE = re.compile(
    r"只减仓|仅减仓|僅減倉|只減倉|平空|平多|平仓|平倉|"
    r"\b(?:reduce[- ]?only|close (?:the |my |a )?(?:short|long|position))\b",
    re.I,
)
# "Do not open a short" forbids opening, so the order may only reduce.
NOT_OPEN = re.compile(
    r"(?:不要|不许|不准|不得|不能|不|别|勿|禁止|严禁|避免)\s*(?:再|新)?\s*"
    r"(?:开空|开多|开仓|開空|開多|開倉|加仓|加倉)|"
    r"\b(?:don['’]?t|do not|never|no|without) (?:open(?:ing)? )?(?:a |any |new )?"
    r"(?:short|long|position)s?\b",
    re.I,
)
# Any other negation near opening, reversing or adding ("不要反手开空", "禁止反向开仓",
# "don't flip short") is not parsed. It is asked about, never guessed.
VAGUE_NOT_OPEN = re.compile(
    r"(?:不|别|勿|禁止|严禁|避免|无需|没|莫)[^，。,.;；！!？?\n]{0,6}?"
    r"(?:开空|开多|开仓|開空|開多|開倉|加仓|加倉|反手|反向|翻空|翻多|做空|做多)|"
    r"\b(?:don['’]?t|do not|never|not|no|without|avoid)\b[^,.;!?\n]{0,24}?"
    r"\b(?:open\w*|short\w*|long|revers\w*|flip\w*|add\w*)\b",
    re.I,
)
OPEN = re.compile(
    r"开空|开多|开仓|開空|開多|開倉|\bopen (?:a |new )?(?:short|long|position)\b",
    re.I,
)
TICKER = re.compile(
    r"(?<![A-Za-z0-9:])([A-Za-z][A-Za-z0-9]{0,9}:[A-Za-z0-9]{1,12}|[A-Z][A-Z0-9]{1,9})"
    r"(?![A-Za-z0-9:])"
)
NOISE = {"USD", "USDC", "HL", "UTC", "IOC", "TP", "SL", "OK", "ID", "AI"}


def requested(text):
    return conditional_order(
        re.sub(r"(?:调|改|设|设置|调整)(?:到|至)\s*\d+\s*倍", "", text)
    ) and not (notification_only(text) or research(text))


def research(text):
    return bool(RESEARCH.search(NO_RESEARCH.sub(" ", text)))


def extended(text):
    return bool(requested(text) and EXTENDED.search(text))


def leverage_only(question):
    """Only an explicit leverage change on its own may become a leverage review."""
    if not re.search(
        r"杠杆|槓桿|倍|逐仓|全仓|逐倉|全倉|\d\s*[xX×]|\b(?:leverage|isolated|cross)\b",
        question,
        re.I,
    ):
        return False
    if requested(question):
        return False
    trading = BUY.search(question) or SELL.search(question)
    if trading and not _NEGATED_ORDER.search(question):
        return bool(
            re.search(r"现在|立即|马上|立刻|先|\b(?:now|immediately|first)\b", question)
        )
    return True


def strategy(text):
    return bool(REPEAT.search(text) or BUILD.search(text))


def rule(text):
    """A strategy or repeated rule that trades."""
    return strategy(text) and bool(TRADE.search(_NEGATED_ORDER.sub(" ", text)))


def asked_terms(answer):
    return (answer or "").startswith((ZH, EN))


# Text the user quotes (a translation, someone else's words) is never a request.
QUOTED = re.compile(r"“[^”]*”|\"[^\"]*\"|「[^」]*」|『[^』]*』|‘[^’]*’")


def unquoted(text):
    return QUOTED.sub(" ", text or "")


# A percentage in any unit: 3%, 3 ％, 3 percent, 3 per cent, 3 pct, 百分之三.
PERCENT = re.compile(
    r"百分之\s*([\d.]+|[零一二两三四五六七八九十百点]+)|"
    r"(\d+(?:\.\d+)?)\s*(?:[%％]|per\s*cent\b|percent\b|pct\b)",
    re.I,
)
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def percent_in(texts):
    return bool(PERCENT.search(" ".join(texts)))


def converted(value, texts, price=False):
    """The user wrote a percentage and this figure is not a number they wrote: it is
    the percentage, or a figure worked out from it. A price equal to a percentage
    they wrote is that percentage, even when the same number is also an amount."""
    joined = re.sub(r"(?<=\d),(?=\d{3})", "", " ".join(texts))
    found = [a or b for a, b in PERCENT.findall(joined)]
    if value is None or not found:
        return False
    value = Decimal(str(value))
    shares = {Decimal(n) for n in found if NUMBER.fullmatch(n)}
    plain = {Decimal(n) for n in NUMBER.findall(PERCENT.sub(" ", joined))}
    return value not in plain or (price and value in shares)


def misread(texts, basis="price", **figures):
    """A figure is not in the role the user wrote it in: a percentage or a figure
    worked out from it used as a price or an amount, a daily move other than the
    percentage they wrote, or one number they wrote once filling two terms."""
    joined = re.sub(r"(?<=\d),(?=\d{3})", "", " ".join(texts))
    shares = [number(a or b) for a, b in PERCENT.findall(joined)]
    plain = [Decimal(n) for n in NUMBER.findall(PERCENT.sub(" ", joined))]
    figures = {k: Decimal(str(v)) for k, v in figures.items() if v is not None}
    if basis == "utc_open" and "threshold" in figures:
        move = figures.pop("threshold")
        if shares and None not in shares and move not in shares:
            return True
    if any(converted(v, texts, price=k == "threshold") for k, v in figures.items()):
        return True
    values = list(figures.values())
    return any(values.count(v) > plain.count(v) > 0 for v in values)


def repeating(question, history):
    """A repeated rule is in play, stated now or in the recent turns of this session.
    An order alert would drop its repetition, so none is proposed for it."""
    recent = [q for q, _ in list(history or ())[-TURNS:]]
    return any(rule(unquoted(q)) for q in (question, *recent))


def segments(question, history):
    """The user's messages for the conditional order this turn may complete: when a
    recent reply was the server's own clarification, the question it clarified and
    every message since, else this message alone. Found by the server's marker on
    its reply, never by the user's wording; quoted text is left out."""
    turns = list(history or ())[-TURNS:]
    for i in range(len(turns) - 1, -1, -1):
        if asked_terms(turns[i][1]):
            asked = (turns[i][0], *(q for q, _ in turns[i + 1 :]), question)
            return tuple(unquoted(q) for q in asked)
    return (unquoted(question),)


def stated(details):
    """Terms from the model's ask_details call, in the shape terms() returns. Only
    what the call states is set; nothing is defaulted."""

    def flag(value, yes, no):
        return None if value is None else yes if value else no

    return dict(
        symbol=frozenset([details.symbol]) if details.symbol else None,
        side=details.side,
        direction=details.direction,
        source=None,
        threshold=details.threshold,
        usd=details.usd,
        contracts=details.contracts,
        quantity=details.quantity,
        leverage=details.leverage,
        cross=flag(details.cross, "cross", "isolated"),
        lasts=details.lasts,
        interval=details.interval,
        reduce=flag(details.reduce, "reduce", "open"),
    )


def number(text):
    if text is None:
        return None
    if text[0].isdigit():
        return Decimal(text)
    digits = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2}
    tens, sep, ones = text.partition("十")
    if not sep:
        return Decimal(digits[text]) if text in digits else None
    if (tens and tens not in digits) or (ones and ones not in digits):
        return None
    return Decimal(digits.get(tens, 1) * 10 + digits.get(ones, 0))


def one(values):
    """A single stated value; two different ones are a contradiction (False)."""
    found = {v for v in values if v is not None}
    if not found:
        return None
    return found.pop() if len(found) == 1 else False


def merged(segments, symbol=None):
    """Terms across the user's messages; a later message corrects an earlier one."""
    found = {}
    for text in segments:
        found |= {k: v for k, v in terms(text, symbol).items() if v is not None}
    if symbol is None and found.get("symbol") and len(found["symbol"]) == 1:
        return merged(segments, next(iter(found["symbol"])))
    return {k: found.get(k) for k in terms("")}


def terms(text, symbol=None):
    words = _NEGATED_ORDER.sub(" ", text)
    found = {}
    coins = {c for c in TICKER.findall(text) if c.upper() not in NOISE}
    exact = {c for c in coins if ":" in c}
    found["symbol"] = frozenset(exact or coins) or None
    buy, sell = bool(BUY.search(words)), bool(SELL.search(words))
    found["side"] = (
        False if buy and sell else "buy" if buy else "sell" if sell else None
    )
    rest = NOT_BELOW.sub(" ", NOT_ABOVE.sub(" ", text))
    up = bool(NOT_BELOW.search(text) or ABOVE.search(rest))
    down = bool(NOT_ABOVE.search(text) or BELOW.search(rest))
    found["direction"] = (
        False if up and down else "above" if up else "below" if down else None
    )
    # Tracking compares the Testnet mid. Another price source must be clarified.
    found["source"] = False if OTHER_PRICE.search(text) else None
    found["threshold"] = one(Decimal(a or b) for a, b in LEVEL.findall(text))
    remaining = LEVEL.sub(" ", text)
    found["usd"] = one(Decimal(a or b) for a, b in MONEY.findall(remaining))
    count = one(number(a or b) for a, b in CONTRACTS.findall(text))
    found["contracts"] = count
    base = (symbol or "").rsplit(":", 1)[-1]
    sizes = [
        Decimal(x) for x in re.findall(rf"实际数量\s*(?:为|是|=|:|：)?\s*{NUM}", text)
    ]
    sizes += [
        Decimal(x) for x in re.findall(rf"\bquantity\s*(?:of|=|:)?\s*{NUM}", text, re.I)
    ]
    if base:
        sizes += [
            Decimal(x)
            for x in re.findall(
                rf"{NUM}\s*(?:个|枚)?\s*{re.escape(base)}(?![A-Za-z0-9])", text, re.I
            )
        ]
    size = one(sizes)
    per = re.search(r"每张|每張|\bper contract\b", text, re.I)
    if size and per and count not in (None, Decimal(1)):
        size = False  # Several contracts of a stated size: ask, never multiply.
    found["quantity"] = size
    found["leverage"] = one(number(x) for x in LEVERAGE.findall(text))
    iso, crs = bool(ISOLATED.search(text)), bool(CROSS.search(text))
    found["cross"] = (
        False if iso and crs else "isolated" if iso else "cross" if crs else None
    )
    found["lasts"] = one(k for k, rx in LASTS if rx.search(text))
    seconds = []
    for n, unit, en, en_unit in INTERVAL.findall(text):
        value = number(n or en or "1")
        u = (unit or en_unit).lower()
        scale = 1 if u.startswith(("秒", "s")) else 3600 if u[0] in "小h" else 60
        seconds.append(value * scale if value is not None else None)
    found["interval"] = one(seconds)
    rest = NOT_OPEN.sub(" ", NOT_REDUCE.sub(" ", text))
    shut = REDUCE.search(rest) or NOT_OPEN.search(text)
    opened = OPEN.search(rest) or NOT_REDUCE.search(text)
    vague = VAGUE_NOT_OPEN.search(NOT_BELOW.sub(" ", NOT_ABOVE.sub(" ", rest)))
    found["reduce"] = (
        False
        if (shut and opened) or vague
        else "reduce"
        if shut
        else "open"
        if opened
        else None
    )
    return found


def exact(coins):
    """One stated coin that Hyperliquid lists under exactly that name."""
    if not coins or len(coins) != 1:
        return False
    (coin,) = coins
    try:
        row = markets.venue(coin)
    except Exception:
        return False
    return bool(row and row.get("coin") == coin)


def gaps(found):
    missing = []
    if not exact(found["symbol"]):
        missing.append("market")
    if not found["side"]:
        missing.append("side")
    if not found["direction"] or found["source"] is False or found.get("met"):
        missing.append("trigger")
    if not found["threshold"]:
        missing.append("price")
    if found["quantity"] is False or found["usd"] is False:
        missing.append("size")
    elif (found["quantity"] is None) == (found["usd"] is None):
        missing.append("size")
    if found["leverage"] is False or found["cross"] is False:
        missing.append("margin")
    elif (found["leverage"] is None) != (found["cross"] is None):
        missing.append("margin")
    if not found["lasts"]:
        missing.append("expiry")
    if not found["interval"]:
        missing.append("cadence")
    if found.get("reduce") is False:
        missing.append("reduce")
    return missing


def closing(found):
    """Whether the user's order may only reduce a position: stated, or a sell
    with nothing said (sells reduce a long unless a short is opened)."""
    stated = {"reduce": True, "open": False}.get(found.get("reduce"))
    return found["side"] == "sell" if stated is None else stated


def mid(coin):
    try:
        row = markets.venue(coin)
        return markets.mid(row) if row else None
    except Exception:
        return None


def resolve(found):
    """Read the exact market's Testnet mid. Without a stated direction, a level
    above the mid means at or above and one below means at or below. A stated
    direction is never changed; if the mid already satisfies it, it is a gap."""
    found = dict(found, price=None, auto=False, met=False)
    if not exact(found["symbol"]) or not found["threshold"]:
        return found
    (coin,) = found["symbol"]
    now = mid(coin)
    if now is None:
        return found
    found["price"] = format(now, "f")
    level = found["threshold"]
    if found["direction"] in ("above", "below"):
        above = found["direction"] == "above"
        found["met"] = now >= level if above else now <= level
    elif found["direction"] is None and now != level:
        found["direction"] = "below" if now > level else "above"
        found["auto"] = True
    return found


def figure(value):
    return int(value) if value == value.to_integral_value() else float(value)


def form(found):
    """Editable suggestions for the missing terms. Only the user's own completed
    message counts; the defaults here are never accepted as confirmation. Without
    one exact Testnet market there is no form and the plain questions stay."""
    if not exact(found["symbol"]):
        return None
    (coin,) = found["symbol"]
    direction = found["direction"] if found["direction"] in ("above", "below") else None
    out = dict(
        symbol=coin,
        side=found["side"] or None,
        threshold=figure(found["threshold"]) if found["threshold"] else None,
        direction=direction,
        basis="price",
        price=found.get("price"),
        interval=int(found["interval"]) if found["interval"] else 300,
        lasts=found["lasts"] or "7d",
        missing=gaps(found),
    )
    if found["quantity"]:
        out["quantity"] = plain(found["quantity"])
    if found["usd"]:
        out["usd"] = figure(found["usd"])
    if found["leverage"]:
        out["leverage"] = int(found["leverage"])
    if found["cross"] in ("cross", "isolated"):
        out["cross"] = found["cross"] == "cross"
    if found.get("reduce") in ("reduce", "open"):
        out["reduce"] = found["reduce"] == "reduce"
    return out


def plain(value):
    return format(value.normalize(), "f")


def noted(found, zh):
    kept = []
    side = {"buy": ("买入", "buy"), "sell": ("卖出", "sell")}.get(found["side"])
    if side:
        kept.append(side[0 if zh else 1])
    if found["contracts"]:
        n = plain(found["contracts"])
        kept.append(f"{n} 张" if zh else f"{n} contract(s)")
    if found["quantity"]:
        q = plain(found["quantity"])
        kept.append(f"实际数量 {q}" if zh else f"quantity {q}")
    if found["usd"]:
        kept.append(f"{plain(found['usd'])} 美元" if zh else f"{found['usd']} USD")
    if found["threshold"]:
        price = plain(found["threshold"])
        if found["direction"] in ("above", "below") and found["source"] is None:
            above = found["direction"] == "above"
            zh_way = "涨到或高于" if above else "跌到或低于"
            en_way = "above" if above else "below"
            now = found.get("price")
            if found.get("auto"):
                zh_way = f"现为 {now}，按{zh_way}"
                en_way = f"now {now}, so at or {en_way}"
            else:
                en_way = f"at or {en_way}"
            kept.append(
                f"Testnet 中间价{zh_way} {price} 美元时触发"
                if zh
                else f"Testnet mid {en_way} {price} USD"
            )
        else:
            kept.append(f"触发价 {price} 美元" if zh else f"trigger level {price} USD")
    if found["leverage"]:
        kept.append(f"{found['leverage']} 倍杠杆" if zh else f"{found['leverage']}x")
    mode = {"cross": ("全仓", "cross"), "isolated": ("逐仓", "isolated")}
    if found["cross"] in mode:
        kept.append(mode[found["cross"]][0 if zh else 1])
    way = {"reduce": ("只减仓", "reduce only"), "open": ("开仓", "opens a position")}
    if found.get("reduce") in way:
        kept.append(way[found["reduce"]][0 if zh else 1])
    return kept


def question_for(gap, found, zh):
    price = found["threshold"] and plain(found["threshold"])
    level = f" {price} 美元" if price else "该价格"
    level_en = f" {price} USD" if price else " that level"
    per = bool(found["contracts"])
    now = found.get("price")
    coin = exact(found["symbol"]) and next(iter(found["symbol"]))
    if gap == "size" and coin and not per:
        base = coin.rsplit(":", 1)[-1]
        verb = ("卖出", "sell") if found["side"] == "sell" else ("买入", "buy")
        return (
            f"{verb[0]}多少 {base}，或按多少美元名义金额{verb[0]}"
            if zh
            else f"How much {base} to {verb[1]}, or the USD notional to {verb[1]}"
        )
    if gap == "trigger" and found.get("met"):
        above = found["direction"] == "above"
        return (
            f"当前 Testnet 中间价 {now} 已{'达到或高于' if above else '达到或低于'}"
            f"{level}，{'涨到' if above else '跌到'}条件已满足，批准后会立即触发。"
            "请调整价格或方向"
            if zh
            else f"The Testnet mid {now} already meets at or "
            f"{'above' if above else 'below'}{level_en}, so it would fire at once. "
            "Adjust the level or direction"
        )
    if gap == "trigger" and price and exact(found["symbol"]) and not found["direction"]:
        reason = (
            (f"当前中间价正好是 {now}" if now else "暂时取不到 Testnet 中间价")
            if zh
            else (
                f"the mid is exactly {now}" if now else "the Testnet mid is unavailable"
            )
        )
        return (
            f"{reason}，请选择涨到或高于{level}，还是跌到或低于{level}时触发"
            if zh
            else f"As {reason}, choose at or above{level_en}, or at or below{level_en}"
        )
    return {
        "market": ("Hyperliquid Testnet 永续合约的准确代码", "Exact Testnet perp"),
        "side": ("买入还是卖出", "Buy or sell"),
        "trigger": (
            f"Testnet 中间价涨到或高于{level}，还是跌到或低于{level}时触发",
            f"Testnet mid at or above{level_en}, or at or below{level_en}",
        ),
        "price": ("触发价格", "Trigger price"),
        "size": (
            "1 张对应的实际数量（基础资产单位）"
            if per
            else "实际数量或美元金额，二选一",
            "Actual base quantity per contract"
            if per
            else "Exact quantity or USD amount, one of them",
        ),
        "margin": (
            "逐仓还是全仓" if found["leverage"] else "杠杆倍数",
            "Isolated or cross margin" if found["leverage"] else "Leverage",
        ),
        "expiry": (
            "有效期：今天、24 小时、7 天或 30 天",
            "Expiry: today, 24h, 7d or 30d",
        ),
        # A known market gets the form, whose suggested interval is 300 seconds.
        "reduce": ("只减仓还是开仓", "Reduce only, or open a position"),
        "cadence": (
            f"检查频率，例如每 {300 if coin else 60} 秒",
            f"Polling interval, such as every {300 if coin else 60}s",
        ),
    }[gap][0 if zh else 1]


def clarify(question, found):
    """Short lines: what was kept, then only the missing terms."""
    zh = bool(re.search(r"[\u4e00-\u9fff]", question))
    kept = noted(found, zh)
    ask = "\n".join(f"- {question_for(g, found, zh)}" for g in gaps(found))
    if zh:
        head = f"{ZH}。" + (f"\n已记下：{'，'.join(kept)}。" if kept else "")
        return (
            f"{head}\n还需确认：\n{ask}\n\n只触发一次。尚未创建任务、调整杠杆或下单。"
        )
    head = f"{EN}." + (f"\nNoted: {', '.join(kept)}." if kept else "")
    return (
        f"{head}\nStill needed:\n{ask}\n\nIt triggers once. No task, leverage "
        "change or order has been made."
    )


def decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def mismatch(found, action):
    """Why the proposal differs from the user's terms (resolved by resolve() when
    the market's mid decided the direction), or None when it matches."""
    missing = gaps(found)
    if missing:
        return "Ask the user for: " + ", ".join(missing) + ". Nothing was created."
    wrong = []
    coins = found["symbol"]
    if coins != {action.symbol}:
        wrong.append("market")
    if found["side"] != action.side:
        wrong.append("side")
    if found["direction"] != action.direction or action.basis != "price":
        wrong.append("trigger")
    if found["threshold"] != decimal(action.threshold):
        wrong.append("price")
    if found["quantity"] is not None:
        if action.usd is not None or found["quantity"] != decimal(action.quantity):
            wrong.append("quantity")
    elif action.quantity is not None or found["usd"] != decimal(action.usd):
        wrong.append("usd")
    stated = found["leverage"]
    if (stated is None) != (action.leverage is None) or (
        stated is not None and stated != action.leverage
    ):
        wrong.append("leverage")
    mode = {"cross": True, "isolated": False}.get(found["cross"])
    if mode != action.cross:
        wrong.append("margin")
    if found["lasts"] != action.lasts:
        wrong.append("expiry")
    if found["interval"] != action.interval:
        wrong.append("cadence")
    if action.side and closing(found) != reduce_only(action.side, action.reduce):
        wrong.append("reduce")
    if wrong:
        return (
            "The proposal differs from the user's terms: "
            + ", ".join(wrong)
            + ". Nothing was created. Use the user's exact terms or ask."
        )
    return None
