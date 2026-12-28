"""Asking the previous check again for another symbol, and hypothetical buys.

"一个月前买nvidia 现在赚了多少钱" starts a single-symbol idea check. "买google呢"
right after it asks the same question for GOOGL. The server keeps that check's
question, method and window and changes only the symbol, so nothing can add a
benchmark, change the method or ask for the window again. A well-known name or a
typed ticker is swapped by the server without the model; another name needs the
model's ticker, confirmed by a name search. None of these messages is an order,
so no trade, alert or task is offered for them.
"""

import re

from app.accounts import receipt
from app.conversation.idea_window import (
    FACTORS,
    LENGTH,
    RULE_AFTER,
    RULE_BEFORE,
    compared,
    duration_only,
    intervals,
    number,
)

# The stored question of a swapped check: the original question, then each swap.
JOIN = " → "
CJK = re.compile(r"[一-鿿]")
# Well-known listings by ticker: Chinese names first, then English names.
COMPANIES = {
    "NVDA": ("英伟达", "辉达", "Nvidia"),
    "GOOGL": ("谷歌", "Google", "Alphabet"),
    "AAPL": ("苹果", "Apple"),
    "MSFT": ("微软", "Microsoft"),
    "AMZN": ("亚马逊", "Amazon"),
    "META": ("脸书", "Meta", "Facebook"),
    "TSLA": ("特斯拉", "Tesla"),
    "NFLX": ("奈飞", "网飞", "Netflix"),
    "AMD": ("超威", "AMD"),
    "INTC": ("英特尔", "Intel"),
    "TSM": ("台积电", "TSMC"),
    "AVGO": ("博通", "Broadcom"),
    "ORCL": ("甲骨文", "Oracle"),
    "QCOM": ("高通", "Qualcomm"),
    "BABA": ("阿里巴巴", "阿里", "Alibaba"),
    "PDD": ("拼多多", "PDD"),
    "JD": ("京东", "JD"),
    "BIDU": ("百度", "Baidu"),
    "NIO": ("蔚来", "NIO"),
    "DIS": ("迪士尼", "Disney"),
    "KO": ("可口可乐", "Coca-Cola"),
    "MCD": ("麦当劳", "McDonald's"),
    "NKE": ("耐克", "Nike"),
    "JPM": ("摩根大通", "JPMorgan"),
    "BRK-B": ("伯克希尔", "Berkshire"),
    "COIN": ("Coinbase",),
    "PLTR": ("Palantir",),
    "UBER": ("优步", "Uber"),
}
SAME = {"GOOG": "GOOGL", "FB": "META", "BRK.B": "BRK-B"}
SUFFIX = re.compile(r"(?:公司|集团|股票|股份)$")

ZH_NAME = r"(?P<name>[A-Za-z][A-Za-z0-9.:^=&'-]{0,14}|[一-鿿]{1,8})"
EN_NAME = r"(?P<name>[A-Za-z][A-Za-z0-9.:^=&'-]{0,14})"
# A question about another symbol ("买google呢", "what about GOOGL").
ASKING = (
    re.compile(
        r"(?:那么?|那如果|如果|要是|假如)?\s*(?:当时|当初)?\s*"
        rf"(?:买入?|持有|换成|换为|改成|改为)?\s*{ZH_NAME}\s*"
        r"(?:呢|的话呢|怎么样|如何|又如何|会怎样)",
        re.I,
    ),
    re.compile(
        r"(?:and|what about|how about)\s+(?:buying\s+|if i(?:'d| had)? bought\s+)?"
        rf"{EN_NAME}(?:\s+(?:stock|shares))?",
        re.I,
    ),
)
# A plain change of symbol ("换成GOOGL", "switch to GOOGL", "GOOGL instead").
CHANGE = (
    re.compile(rf"(?:换成|换为|改成|改为)\s*{ZH_NAME}", re.I),
    re.compile(rf"(?:switch|change)\s+(?:it\s+)?to\s+{EN_NAME}", re.I),
    re.compile(rf"{EN_NAME}\s+instead", re.I),
)
# A question about buying something, anywhere in the message.
ABOUT_BUYING = re.compile(
    r"(?:买入?|持有)\s*[A-Za-z一-鿿][A-Za-z0-9一-鿿.:-]{0,14}\s*"
    r"(?:呢|的话呢|怎么样|如何|会怎样)|\b(?:what|how) about\b",
    re.I,
)
# Words that name a time, a metric, a side or a refusal, never another symbol.
NOT_NAME = re.compile(
    r"不|别|没|勿|吗|卖|空|现在|今天|明天|昨天|刚才|之前|之后|以后|这|那|它|"
    r"收益|回报|回撤|胜率|波动|风险|成本|手续费|费用|分红|杠杆|涨幅|跌幅|结果|原因|"
    r"别的|其他|其它|^(?:it|that|this|them|now|today|selling|shorting|short|sell|"
    r"returns?|drawdown|risk|fees?|the|a)$",
    re.I,
)
# Further clauses a swap may carry: a new window, or the same basis restated.
WINDOW = (
    re.compile(
        r"(?:改成|改为|换成|用|按|看)?\s*(?:过去|最近|近|前)?\s*"
        rf"(?:{LENGTH.pattern})\s*的?(?:窗口|区间|时间)?",
        re.I,
    ),
    re.compile(
        rf"(?:over\s+|for\s+|in\s+)?(?:the\s+)?(?:last|past)\s+(?:{LENGTH.pattern})",
        re.I,
    ),
)
BASIS = re.compile(
    r"(?:只|仅|就)(?:算|看|要|计算)[^，,。；;]{0,12}?(?:收益|回报|盈亏|赚了?多少)率?|"
    r"(?:不|别|无需|不用|不要)(?:要|用|需要)?(?:加|做|跟|和|与)?(?:对比|比较)?"
    r"(?:基准|大盘|指数|对比|比较)(?:基准|标的)?|"
    r"持有(?:到|至)(?:今天|现在|今日)的?(?:收益|回报)?|"
    r"(?:just|only)\s+(?:the\s+)?(?:holding\s+)?(?:return|gain|profit)s?"
    r"(?:\s+(?:to|until)\s+(?:today|now))?|"
    r"(?:no|without(?:\s+a)?)\s+(?:benchmark|comparison)s?",
    re.I,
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
# Another asset in a title or hypothesis: a benchmark or comparison was added.
COMPARE = re.compile(
    r"对比|跑赢|跑输|超额|基准|大盘|相对于|相比|哪个|谁|"
    r"\bvs\.?|\bversus\b|\bbenchmark|\boutperform|\brelative to\b|\bcompared?\b|"
    r"\bthan\b",
    re.I,
)
COMMON = {"USD", "USDC", "ETF", "AI", "US", "IPO", "CEO", "EPS", "PE", "UTC"}


def hypothetical(question):
    """What a past buy would have earned: a question, never an order to place."""
    return bool(HISTORY.search(question)) and not IMMEDIATE.search(question)


def asking(question):
    """A question about buying another symbol ("买google呢，先别跑") is not an order."""
    return bool(ABOUT_BUYING.search(question)) and not IMMEDIATE.search(question)


def clauses(question):
    parts = re.split(r"[，,；;。？?！!]+", question.strip())
    return [p.strip() for p in parts if p.strip()]


def named(clause):
    """The symbol a swap clause names, or None."""
    for pattern in (*ASKING, *CHANGE):
        if (m := pattern.fullmatch(clause)) and not NOT_NAME.search(m["name"]):
            return m["name"]
    return None


def parse(question):
    """A swap and its optional window and basis clauses: the name and any new
    window. Any other clause (a delay, a refusal, a question) makes it None."""
    first, *rest = clauses(question) or [""]
    if (name := named(first)) is None:
        return None
    days = None
    for clause in rest:
        if any(p.fullmatch(clause) for p in WINDOW):
            found = intervals(clause)
            if days is not None or len(found) != 1:
                return None
            (days,) = found
        elif not BASIS.fullmatch(clause):
            return None
    return {"name": name, "days": days}


def shaped(question):
    """Whether the message reads as a swap, before any check is known."""
    return parse(question) is not None


def base(symbol):
    return str(symbol).rsplit(":", 1)[-1].upper()


def known(symbol):
    key = SAME.get(base(symbol), base(symbol))
    return key if key in COMPANIES else None


def company(name):
    """The ticker a well-known name or an upper-case typed ticker stands for. A
    typed ticker stays as typed: GOOG and GOOGL are different share classes."""
    key = SUFFIX.sub("", name.strip())
    if key.upper() in COMPANIES:
        return key.upper()
    for ticker, names in COMPANIES.items():
        if any(key.casefold() == n.casefold() for n in names):
            return ticker
    return key if re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z]{1,2})?", key) else None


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
    if not check or not (found := parse(question)):
        return None
    ticker = company(found["name"])
    if ticker and ticker == (known(check["symbols"][0]) or base(check["symbols"][0])):
        return None
    days = check["days"] if found["days"] is None else found["days"]
    return check | {
        "days": days,
        "name": found["name"],
        "ticker": ticker,
        # The same bounds as any idea check; a stated window outside them is refused.
        "invalid": not 1 <= days <= 1095,
    }


def new_symbol(swap, symbols):
    """The first proposed symbol other than the previous one; the rest is ignored."""
    old = base(swap["symbols"][0])
    return next((s for s in symbols if base(s) != old), None)


def days_text(text, days):
    """Each look-back the text names becomes the check's window."""

    def change(m):
        before, after = m.string[: m.start()], m.string[m.end() :]
        if RULE_BEFORE.search(before) or RULE_AFTER.match(after):
            return m[0]
        count, unit = m.groups()
        n = number(count.lower())
        if compared(before, after, n, unit):
            return m[0]
        if n * FACTORS.get(unit.lower().removesuffix("s"), 1) == days:
            return m[0]
        if unit.lower().removesuffix("s") in ("天", "日", "day", "d"):
            # Keep the wording around the count: "30个日历日" becomes "14个日历日".
            start, end = m.start(1) - m.start(), m.end(1) - m.start()
            return m[0][:start] + str(days) + m[0][end:]
        return f"{days}天" if CJK.search(unit) else f"{days} days"

    return LENGTH.sub(change, text)


def word(name):
    return rf"(?<![A-Za-z0-9:]){re.escape(name)}(?![A-Za-z0-9])"


def rename(text, swap, symbol):
    """The previous company's names and ticker become the new symbol's."""
    old = swap["symbols"][0]
    names = COMPANIES.get(known(symbol) or "", ()) or (swap["name"],)
    zh = next((n for n in names if CJK.search(n)), symbol)
    en = next((n for n in names if not CJK.search(n)), symbol)
    tickers = "|".join(re.escape(n) for n in dict.fromkeys((old, base(old))))
    for name in sorted(COMPANIES[known(old)], key=len, reverse=True):
        # "英伟达（NVDA）" as a whole, so a name without a Chinese form is not doubled.
        new = zh if CJK.search(name) else en
        pair = new if new == symbol else f"{new}（{symbol}）"
        text = re.sub(
            rf"{re.escape(name)}\s*[（(]\s*(?:{tickers})\s*[)）]",
            lambda _, pair=pair: pair,
            text,
            flags=re.I,
        )
    for name in sorted(COMPANIES[known(old)], key=len, reverse=True):
        if CJK.search(name):
            text = text.replace(name, zh)
        else:
            text = re.sub(word(name), lambda _: en, text, flags=re.I)
    for name in dict.fromkeys((old, base(old))):
        text = re.sub(word(name), lambda _: symbol, text, flags=re.I)
    return text


def clean(text, symbol, name=""):
    """No other asset: no comparison word and no other ticker. In Chinese text
    any Latin word other than the symbol or the user's name counts as one."""
    if COMPARE.search(text):
        return False
    allowed = COMMON | {base(symbol), name.upper()}
    if CJK.search(text):
        words = {w.upper() for w in re.findall(r"[A-Za-z][A-Za-z.-]{1,}", text)}
    else:
        words = set(re.findall(r"(?<![A-Za-z0-9])[A-Z]{2,6}(?![A-Za-z0-9])", text))
    return not words - allowed


def method(swap, symbol, proposed):
    """The previous method with its ticker replaced; a generic one stays as it is.
    One that names the company around its ticker ("英伟达（NVDA）") cannot be
    swapped in place, so a clean proposed method stands in, or None."""
    old, text = swap["symbols"][0], swap["method"] or ""
    names = "|".join(re.escape(n) for n in dict.fromkeys((old, base(old))))
    if re.search(rf"[（(]\s*(?:{names})\s*[)）]", text, re.I):
        return proposed if clean(proposed, symbol, swap["name"]) else None
    for name in dict.fromkeys((old, base(old))):
        text = re.sub(word(name), lambda _: symbol, text, flags=re.I)
    return text


def spec(swap, symbol, idea=None):
    """The new check. A well-known previous company is renamed by the server;
    otherwise the model's title and hypothesis for the new symbol stand, if they
    name no other asset. None when the check cannot be built safely."""
    days = swap["days"]
    if known(swap["symbols"][0]):
        title = rename(swap["title"] or symbol, swap, symbol)
        claim = rename(swap["hypothesis"], swap, symbol)
        how = rename(swap["method"], swap, symbol)
    elif idea is None:
        return None
    else:
        title, claim = idea.title, idea.hypothesis
        if not clean(f"{title} {claim}", symbol, swap["name"]):
            return None
        if not (how := method(swap, symbol, idea.method)):
            return None
    return {
        "title": days_text(title, days)[:80],
        "hypothesis": days_text(claim, days)[:600],
        "symbols": [symbol],
        "days": days,
        "method": days_text(how, days)[:600],
    }


def confirmed(swap, symbol, search):
    """Whether the proposed ticker is the one the user named: the well-known or
    typed ticker, or else one a name search returns. A failed search confirms
    nothing."""
    if swap["ticker"]:
        return base(symbol) == base(swap["ticker"])
    try:
        found = search(swap["name"])
    except Exception:
        return False
    return any(base(m.get("symbol")) == base(symbol) for m in found.get("matches", []))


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


def unconfirmed(swap, question):
    name = swap["name"]
    if CJK.search(question):
        return (
            f"没有开始验证：无法确认「{name}」对应的代码，或提议改了原来的口径。"
            "请直接给出代码，例如 GOOGL。"
        )
    return (
        f"Nothing started: I could not confirm the ticker for {name}, or the "
        "proposal changed the previous basis. Please give the ticker, for example "
        "GOOGL."
    )


def out_of_range(question):
    if CJK.search(question):
        return "没有开始验证：区间需要在 1 到 1095 天之间，请重新给出天数。"
    return "Nothing started: the window must be 1 to 1095 days. Please give another."
