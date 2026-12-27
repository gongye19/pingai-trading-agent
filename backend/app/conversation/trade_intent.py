"""Refuse incompatible trade proposals before the Agent can create a review."""

import re
from decimal import Decimal

from app.contracts import Action, dangerous, direct_order_requested, reduce_only
from app.errors import Invalid
from app.market import markets

CAPABILITIES = """
Describe available actions from the tools, even when the user is not connected.
Capability questions are read-only. Distinguish a missing permission from a missing
feature. Chat reviews Testnet perp orders (including builder markets unless isolated
only), closes, TP/SL, modify, cancel, cancel_all on one perp dex, leverage, USDC spot
orders and single spot cancellations. For spot use market=spot and the exact coin
from find_market, never a guessed @index or a perp. Spot sells require owned tokens.
Post-only requires a limit and postOnly=true. Native TWAP uses minutes and optional
randomize. It executes over time without a fixed execution price. twap_active means
accepted, not filled. Cancel a workspace TWAP with twap_cancel and its twapId.
Never retry an unknown submission. Never substitute a different market or order type.
Trading alerts and strategy execution remain perp only.
Account-page operations and Advanced Plans require manual navigation, never a chat
trade or approval. Direct users there for iceberg, trailing stops, multi-leg,
combined conditions or copy plans. Advanced Plans use capped, non-atomic perp
IOC child orders. Account Operations require the owner to sign spot/perp USDC
transfers, validator delegation or undelegation, account-mode changes, staking
deposits/withdrawals and Testnet withdraw3 to the same owner address only. Direct
the owner to Account to verify available options and sign there. Vault details
are read-only. For test funds use the official Testnet faucet. Never claim a page
action was started in chat. Never offer mainnet or funding from chat.
"""

PAGE = re.compile(
    r"冰山|(?:追踪|追蹤|跟踪|跟蹤|移动|移動)止[盈损損]|多腿|组合条件|組合條件|复合条件|跟单|跟單|复制交易|"
    r"划转|劃轉|转账|轉帳|转入|转出|充值|入金|出金|提现|提款|质押|委托验证|解委托|取消委托质押|金库|"
    r"水龙头|faucet|withdraw3|账户操作|账户模式|统一账户|组合保证金|切换.{0,8}模式|"
    r"\b(?:iceberg|trailing(?:[ -]stop)?|multi[ -]?leg|"
    r"(?:combined|compound|multi)[ -]?conditions?|"
    r"copy[ -]?(?:trad\w*|orders?)|mirror trading|transfers?|deposits?|withdraw\w*|"
    r"vaults?|(?:un)?delegat\w*|(?:un)?stak\w*|account mode|"
    r"portfolio margin|unified account)\b",
    re.I,
)
CANCEL = re.compile(r"撤|取消|cancel", re.I)
TWAP = re.compile(r"twap|时间加权|時間加權|分时均价", re.I)
SPOT = re.compile(r"现货|現貨|spot|@[0-9]+|/USDC", re.I)
POST = re.compile(
    r"只挂单|仅挂单|只做挂单|只做 maker|只做市|只掛單|"
    r"post[ -]?only|maker[ -]?only|\balo\b",
    re.I,
)


def refusal(question: str, action: Action) -> str | None:
    if not dangerous(action):
        return None
    if re.search(r"主网|主網|main[ -]?net|实盘|real money", question, re.I):
        return "Only Testnet is supported. No approval created."
    if PAGE.search(question):
        return "Use Advanced Plans or Account Operations manually under Account."
    if re.search(
        r"支持|能否|可不可以|可以.{0,20}吗|如何|怎么|有哪些|做什么|"
        r"what can|do you support|how (?:can|do|to)|can you (?:do|place|trade)",
        question,
        re.I,
    ):
        return "Explain capabilities and permissions without creating a review."
    if action.kind in ("order", "close", "twap") and not direct_order_requested(
        question
    ):
        return "No direct order requested. Preserve conditions or ask first."
    mismatch = "Market or order type mismatch. Clarify first."
    if conflict(question, action):
        return mismatch
    if bool(SPOT.search(question)) != (action.market == "spot"):
        return mismatch
    if action.market == "spot":
        ids = set(re.findall(r"@[0-9]+", question))
        if ids and ids != {action.symbol}:
            return mismatch
    if bool(TWAP.search(question)) != (action.kind in ("twap", "twap_cancel")):
        return mismatch
    if action.kind in ("cancel", "twap_cancel", "cancel_all"):
        if (
            action.market == "spot"
            or action.kind == "twap_cancel"
            or POST.search(question)
        ) and (
            not CANCEL.search(question)
            or re.search(r"不要|别|勿|do not|don't|status|查看|查询", question, re.I)
        ):
            return mismatch
    elif bool(POST.search(question)) != action.postOnly:
        return mismatch
    if (
        action.kind == "order"
        and re.search(r"限价|limit", question, re.I)
        and action.limit is None
    ):
        return mismatch
    return None


# Compare recognizable terms with the tool proposal. Never construct an order by
# parsing chat and never infer trading permissions from a ticker or amount.
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
PRICE = re.compile(
    rf"(?:限价|限價|价格|单价|以|按|\bat\b|\blimit(?: price)?\b)"
    rf"\s*(?:为|是|价|at|of|:|：|=)?\s*[$￥]?\s*({NUMBER})"
    rf"|[$]?\s*({NUMBER})\s*(?:美元|USDC?)?\s*(?:限价|限價|limit\b)",
    re.I,
)
AMOUNT = re.compile(
    rf"(?:[$]|USDC?)\s*({NUMBER})|({NUMBER})\s*(?:美元|美金|USDC?|U\b)", re.I
)
DURATION = re.compile(
    r"(\d+(?:\.\d+)?|[一二两三四五六七八九十]+)\s*[-个 ]?"
    r"(分钟|分鐘|小时|小時|minutes?|mins?|hours?|hrs?|[hm]\b)",
    re.I,
)
# Consume the whole mixed duration before its trailing "half hour" can match.
HOURS = "zero one two three four five six seven eight nine ten eleven twelve".split()
HALF_HOUR = re.compile(
    r"(?:(\d+|[一二两三四五六七八九十]+)\s*[个個]?\s*)?半\s*[个個]?\s*小[时時]|"
    rf"\b(\d+|an|{'|'.join(HOURS)})[ -]+(?:"
    r"and[ -]+a[ -]+half[ -]+(?:hours?|hrs?)|"
    r"(?:hours?|hrs?)[ -]+and[ -]+a[ -]+half)\b|"
    r"\b(?:half(?:[ -]an)?|1/2)[ -]?(?:hours?|hrs?|h)\b",
    re.I,
)
RANDOM = r"(?:随[机機]|隨機|random(?:ly|i[sz](?:ed?|ation|ing))?)"
FIXED = re.compile(
    rf"(?:不(?:要|用|需要|许)?|别|勿|禁止|无需|取消|关闭|禁用|非|"
    rf"\b(?:no|non|not|without|never|don't|don’t|disable|avoid)\b)"
    rf"[\s-]*(?:采用|採用|使用|开启|启用|用|use|enable|any)?\s*{RANDOM}|"
    rf"{RANDOM}\s*(?:关闭|禁用|关|[:=]?\s*(?:false|off|no)\b)|"
    r"固定间隔|均匀执行|\b(?:fixed|regular|even) intervals\b",
    re.I,
)
NEGATIVE = re.compile(
    r"(?:不要|不用|不许|别|勿|不使用|禁止|无需|不想|不需要|"
    r"do not|don't|never|without|no\b)\s*(?:再|用|使用|use\s+)?\s*"
    r"(?:TWAP|时间加权|现货|永续|spot|post[ -]?only|只挂单)",
    re.I,
)


def duration_minutes(text, unit):
    if text[0].isdigit():
        value = Decimal(text)
    else:
        digits = {c: i for i, c in enumerate("零一二三四五六七八九")}
        digits["两"] = 2
        tens, sep, ones = text.partition("十")
        if sep:
            value = digits.get(tens or "一", -100) * 10 + digits.get(ones or "零", -100)
        else:
            value = digits.get(text, -1)
    return value * (60 if unit.startswith(("小", "h", "H")) else 1)


def money_conflict(question: str, action: Action) -> bool:
    # Remove prices before looking for USD amounts, e.g. "Buy $20 at $1900".
    remaining = question
    for price in PRICE.finditer(question):
        value = Decimal((price[1] or price[2]).replace(",", ""))
        if action.limit is None or value != Decimal(str(action.limit)):
            return True
        remaining = remaining.replace(price.group(), " ")
    return any(
        Decimal((a or b).replace(",", "")) != Decimal(str(action.usd))
        for a, b in AMOUNT.findall(remaining)
    )


def twap_conflict(question: str, action: Action) -> bool:
    def half_hour(match):
        count = (match[1] or match[2] or "0").lower()
        if count == "an":
            count = "one"
        if count in HOURS:
            count = str(HOURS.index(count))
        return f"{duration_minutes(count, 'hours') + 30} minutes"

    duration = HALF_HOUR.sub(half_hour, question)
    if any(
        duration_minutes(n, u) != action.minutes for n, u in DURATION.findall(duration)
    ):
        return True
    # Consume negative phrases first so "do not randomize" cannot count as opt-in.
    remaining, fixed = FIXED.subn(" ", question)
    randomized = re.search(RANDOM, remaining, re.I)
    return bool((fixed and action.randomize) or (randomized and not action.randomize))


def conflict(question: str, action: Action) -> bool:
    if NEGATIVE.search(question):
        return True
    if action.kind in ("twap_cancel", "cancel"):
        # The market id @1035 must never be mistaken for an order id.
        ids = re.findall(r"(?<![A-Za-z0-9@])\d+(?![A-Za-z0-9])", question)
        return bool(ids and set(ids) != {action.twapId or action.oid})
    if action.kind not in ("order", "twap"):
        return False
    if action.kind == "twap" and twap_conflict(question, action):
        return True
    if action.side == "sell" and re.search(
        r"买|做多|开多|平空|\bbuy\b", question, re.I
    ):
        return True
    if action.side == "buy" and re.search(
        r"卖|做空|开空|平多|\bsell\b", question, re.I
    ):
        return True
    if action.market == "perp":
        reduce = reduce_only(action.side, action.reduce)
        if reduce and re.search(
            r"开空|做空|做多|开多|open (?:a )?(?:short|long)", question, re.I
        ):
            return True
        if not reduce and re.search(
            r"平空|平多|只减仓|reduce[ -]?only", question, re.I
        ):
            return True
    return money_conflict(question, action)


def check_market(question: str, action: Action) -> None:
    """Resolve named assets against the venue, including sparse @pair symbols."""
    words = set(re.findall(r"[A-Z][A-Z0-9_-]*(?:[.][A-Z0-9_-]+)*", question.upper()))
    rows = markets.directory()
    if action.market == "spot":
        meta = markets.call("spotMeta")
        rows = list(markets.spot_rows(meta)) + rows
        base = next((r["base"] for r in rows if r["coin"] == action.symbol), None)
        if not base:
            raise Invalid("Select an exact Testnet spot pair")
        if any(
            quote.upper() != "USDC"
            for quote in re.findall(r"/([A-Za-z0-9]+)", question)
        ):
            raise Invalid("Only USDC spot pairs can be traded")
    else:
        base = action.symbol.rsplit(":", 1)[-1]
    # Ignore words which are also token names in some venue directories.
    words -= set(
        "BUY SELL A AT OF ON IN NOW WITH FOR TO LIMIT MARKET "
        "USD USDC TWAP SPOT TESTNET PERP POST ONLY".split()
    )
    named = words & {r["base"].upper() for r in rows if r.get("base")}
    if named and named != {base.upper()}:
        raise Invalid("The proposed market contradicts the named asset. Clarify first.")
