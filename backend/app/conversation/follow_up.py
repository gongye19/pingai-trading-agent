"""Asking the previous check again for another symbol, and hypothetical buys.

"一个月前买nvidia 现在赚了多少钱" starts a single-symbol idea check. "买google呢"
right after it asks the same question for GOOGL: the server keeps that check's
hypothesis, method and window and takes only the new symbol from the model, so
nothing can add a benchmark, change the method or ask for the window again.
Neither message is an order, so no trade, alert or task is offered for them.
"""

import re

from app.accounts import receipt
from app.conversation.idea_window import FACTORS, LENGTH, duration_only, number

# The stored question of a swapped check: the original question, then each swap.
JOIN = " → "
CJK = re.compile(r"[一-鿿]")
NAME = r"(?P<name>[A-Za-z][A-Za-z0-9.:^=-]{0,14}|[一-鿿]{1,8})"
SWAPS = (
    re.compile(
        r"(?:那么?|那如果|如果|要是|假如)?\s*(?:当时|当初)?\s*"
        rf"(?:买入?|持有|换成|换为|改成|改为)?\s*{NAME}\s*"
        r"(?:呢|的话呢|怎么样|如何|又如何|会怎样)",
        re.I,
    ),
    re.compile(rf"(?:换成|换为|改成|改为)\s*{NAME}", re.I),
)
# Words that name a time, a metric, a side or a refusal, never another symbol.
NOT_NAME = re.compile(
    r"不|别|没|勿|吗|卖|空|现在|今天|明天|昨天|刚才|之前|之后|以后|这|那|它|"
    r"收益|回报|回撤|胜率|波动|风险|成本|手续费|费用|分红|杠杆|涨幅|跌幅|结果|原因|"
    r"别的|其他|其它",
)
PAST = (
    r"(?:\d+|[一二两三四五六七八九十半]+)\s*个?\s*(?:天|日|周|星期|月|季度|年)\s*"
    r"(?:前|之前|以前)|去年|上个?月|上周|年初|月初|当时|当初|那时候?"
)
HISTORY = re.compile(
    rf"(?:{PAST})[^。？?!！]{{0,16}}?(?:买入?|入手|持有|投入?|定投)"
    r"[^。？?!！]{0,24}?(?:赚|亏|收益|回报|盈亏|涨了|跌了|多少)|"
    r"\b(?:if|had)\b[^.?!]{0,30}\b(?:bought|invested)\b[^.?!]{0,40}"
    r"\b(?:ago|last (?:week|month|year))\b|"
    r"\bbought\b[^.?!]{0,30}\b(?:ago|last (?:week|month|year))\b[^.?!]{0,40}"
    r"\b(?:now|today|made|make|return|gain|profit|worth)\b",
    re.I,
)
IMMEDIATE = re.compile(
    r"立即|马上|立刻|帮我(?:买|卖|下单|平)|给我(?:买|卖)|现在就?(?:买|卖|下单|平)|"
    r"\b(?:buy|sell) (?:it )?now\b|\bright now\b|\bplace (?:an? )?order\b",
    re.I,
)


def hypothetical(question):
    """What a past buy would have earned: a question, never an order to place."""
    return bool(HISTORY.search(question)) and not IMMEDIATE.search(question)


def clauses(question):
    parts = re.split(r"[，,；;。？?！!]+", question.strip())
    return [p.strip() for p in parts if p.strip()]


def named(clause):
    """The symbol a swap clause names, or None."""
    for pattern in SWAPS:
        if (m := pattern.fullmatch(clause)) and not NOT_NAME.search(m["name"]):
            return m["name"]
    return None


def shaped(question):
    """Whether the message reads as a swap, before any check is known."""
    parts = clauses(question)
    return len(parts) == 1 and named(parts[0]) is not None


def follows(turns, row):
    """Whether the last real turn of this conversation started this check."""
    turns = [t for t in turns if not receipt(t) and not t.get("pending")]
    if not turns:
        return False
    last = turns[-1]
    links = [last.get("tool"), *(last.get("tools") or [])]
    if any(isinstance(x, dict) and str(x.get("id")) == str(row["id"]) for x in links):
        return True
    asked = str(row.get("idea_question") or "").split(JOIN)[-1].strip()
    if not asked:
        return False
    said = str(last.get("question") or "").strip()
    if said == asked:
        return True
    before = str(turns[-2].get("question") or "").strip() if len(turns) > 1 else ""
    return duration_only(said) and before == asked


def latest(runs, turns):
    """The check the last real turn started, when it is the only one and a
    single-symbol idea. Its spec is what a swap inherits."""
    linked = [r for r in runs or () if follows(turns, r)]
    if len(linked) != 1:
        return None
    (row,) = linked
    spec = row["spec"] or {}
    symbols = spec.get("symbols")
    if (
        row["kind"] != "idea"
        or row["state"] not in ("active", "completed")
        or not isinstance(symbols, list)
        or len(symbols) != 1
    ):
        return None
    keep = ("title", "hypothesis", "symbols", "days", "method")
    return (
        {"id": str(row["id"]), "state": row["state"]}
        | {k: spec.get(k) for k in keep}
        | {"question": str(row.get("idea_question") or spec.get("title") or "")}
    )


def inherit(question, check):
    """The check this message asks again for another symbol, with its window."""
    if not check:
        return None
    parts = clauses(question)
    if len(parts) != 1 or named(parts[0]) is None:
        return None
    return check | {"was": check["days"]}


def base(symbol):
    return str(symbol).rsplit(":", 1)[-1].upper()


def new_symbol(swap, symbols):
    """The first proposed symbol other than the previous one; the rest is ignored."""
    old = base(swap["symbols"][0])
    return next((s for s in symbols if base(s) != old), None)


def days_text(text, was, days):
    if was == days:
        return text

    def change(m):
        count, unit = m.groups()
        value = number(count.lower()) * FACTORS.get(unit.lower().removesuffix("s"), 1)
        if value != was:
            return m[0]
        return f"{days}天" if CJK.search(text) else f"{days} days"

    return LENGTH.sub(change, text)


# Another asset in the title or hypothesis: a benchmark or comparison was added.
COMPARE = re.compile(
    r"对比|跑赢|跑输|超额|基准|大盘|相对于|\bvs\.?|\bversus\b|\bbenchmark|"
    r"\boutperform|\brelative to\b",
    re.I,
)
TICKERS = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,6}(?![A-Za-z0-9])")
COMMON = {"USD", "USDC", "ETF", "AI", "US", "IPO", "CEO", "EPS", "PE", "UTC"}


def clean(text, symbol):
    others = set(TICKERS.findall(text)) - COMMON - {base(symbol)}
    return not COMPARE.search(text) and not others


def method(swap, symbol, proposed):
    """The previous method with its ticker replaced; a generic one stays as it is.
    One that names the company around its ticker ("英伟达（NVDA）") cannot be
    swapped in place, so a clean proposed method stands in, or None."""
    old, text = swap["symbols"][0], swap["method"] or ""
    names = [re.escape(n) for n in dict.fromkeys((old, base(old)))]
    bracket = rf"[（(]\s*(?:{'|'.join(names)})\s*[)）]"
    if re.search(bracket, text, re.I):
        text = proposed if clean(proposed, symbol) else None
    else:
        for name in names:
            text = re.sub(
                rf"(?<![A-Za-z0-9:]){name}(?![A-Za-z0-9])",
                lambda _: symbol,
                text,
                flags=re.I,
            )
    return text and days_text(text, swap["was"], swap["days"])[:600]


def spec(swap, symbol, idea):
    """The new check: the model's title and hypothesis for the new symbol, which
    must name no other asset, with the previous method and window. None when the
    proposal compares or adds a symbol."""
    if not clean(f"{idea.title} {idea.hypothesis}", symbol):
        return None
    if not (how := method(swap, symbol, idea.method)):
        return None
    return {
        "title": days_text(idea.title, swap["was"], swap["days"])[:80],
        "hypothesis": days_text(idea.hypothesis, swap["was"], swap["days"])[:600],
        "symbols": [symbol],
        "days": swap["days"],
        "method": how,
    }


def asked(swap, question):
    """The stored question: the original one, then this swap."""
    return (swap["question"].split(JOIN)[0] + JOIN + question.strip())[:3000]


def reply(done, question):
    symbol, days = done["symbol"], done["days"]
    if CJK.search(question):
        if done["started"]:
            return (
                f"已沿用上一项验证的问题、{days} 天窗口和收益口径，开始验证 {symbol}。"
                "完成后结果会发到本对话和 Experiments 的 Ideas。"
            )
        return f"同样的 {symbol} {days} 天验证已在本对话运行，没有重复启动。"
    if done["started"]:
        return (
            f"Started the same check for {symbol}: the previous question, "
            f"{days}-day window and return basis. The result will appear here and "
            "in Experiments under Ideas."
        )
    return f"The same {days}-day check for {symbol} is already running here."
