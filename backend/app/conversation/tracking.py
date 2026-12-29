"""Conditional orders keep their own terms until the user has stated every one.

The terms come from the conversation's stored draft (task_state): what the task
reading found in the user's own words, each number checked against them. The
server works out what is still missing and asks only that, and a proposed order
must match the draft exactly. Never build an order from chat and never fill a gap
with a default or the leverage. The Testnet mid may only set a direction the user
left unstated; it never overrides a stated one.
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

# Older approvals stored the request words only. These patterns tell whether such
# a row was a conditional order, so it needs a new review (approvals.unsafe_legacy).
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
BUY = re.compile(r"买|買|做多|开多|開多|\b(?:buy|long)\b", re.I)
SELL = re.compile(r"卖|賣|做空|开空|開空|\b(?:sell|short)\b", re.I)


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


# Text the user quotes (a translation, someone else's words) is never a request.
QUOTED = re.compile(r"“[^”]*”|\"[^\"]*\"|「[^」]*」|『[^』]*』|‘[^’]*’")


def unquoted(text):
    return QUOTED.sub(" ", text or "")


def from_draft(draft):
    """The draft's terms in the shape gaps(), resolve(), form() and mismatch() read.
    Only what the user stated is set; nothing is defaulted."""

    def term(name):
        entry = draft["terms"].get(name)
        return entry["value"] if entry else {}

    trigger, amount = term("trigger"), term("amount")
    size = Decimal(str(amount["value"])) if amount else None
    unit = amount.get("unit")
    reduce = term("reduce")
    symbols = draft["terms"].get("symbols")
    return dict(
        symbol=frozenset(s["ticker"] for s in symbols["value"]) if symbols else None,
        side=term("trade").get("side"),
        direction=trigger.get("direction"),
        # A direction the reading gave without the user's words: asked.
        unsure=bool(trigger.get("unsure")),
        # Tracking compares the Testnet mid. Another price source must be clarified.
        source=False if trigger.get("other_price") else None,
        threshold=Decimal(str(trigger["price"])) if trigger else None,
        basis=trigger.get("basis", "price"),
        usd=size if unit == "usd" else None,
        contracts=size if unit == "contracts" else None,
        quantity=size if unit == "quantity" else None,
        leverage=term("leverage").get("times"),
        cross=term("margin").get("mode"),
        lasts=term("lasts").get("period"),
        interval=term("cadence").get("seconds"),
        reduce=None if not reduce else "reduce" if reduce["only"] else "open",
        # Leverage, margin, a quantity or reduce-only: every term is the user's.
        strict=bool(
            {"leverage", "margin", "reduce"} & draft["terms"].keys()
            or unit not in (None, "usd")
        ),
    )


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
    if found.get("strict", True) and not found["lasts"]:
        missing.append("expiry")
    if found.get("strict", True) and not found["interval"]:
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
    percent = found.get("basis", "price") != "price"
    if not exact(found["symbol"]) or not found["threshold"] or percent:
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
    elif found["direction"] is None and now != level and not found.get("unsure"):
        found["direction"] = "below" if now > level else "above"
        found["auto"] = True
    return found


def figure(value):
    return int(value) if value == value.to_integral_value() else float(value)


def form(found):
    """Editable suggestions for the missing terms. Only the user's own completed
    message counts; the defaults here are never accepted as confirmation. Without
    one exact Testnet market there is no form and the plain questions stay."""
    if not exact(found["symbol"]) or found.get("basis", "price") != "price":
        return None
    (coin,) = found["symbol"]
    # A direction the mid already meets is the user's to choose again.
    stated = found["direction"] in ("above", "below") and not found.get("met")
    direction = found["direction"] if stated else None
    out = dict(
        symbol=coin,
        side=found["side"] or None,
        threshold=figure(found["threshold"]) if found["threshold"] else None,
        direction=direction,
        basis="price",
        # Testnet conditional orders run on perps; spot never reaches a form.
        market="perp",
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
    if found["threshold"] and found.get("basis", "price") != "price":
        pct = plain(found["threshold"])
        way = {"above": ("涨", "rise"), "below": ("跌", "drop")}.get(found["direction"])
        kept.append(
            f"较 UTC 当日开盘{way[0] if way else '变动'} {pct}% 时触发"
            if zh
            else f"a {pct}% {way[1] if way else 'move'} from the UTC open"
        )
    elif found["threshold"]:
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
    if gap == "trigger" and price and found.get("basis", "price") != "price":
        return (
            f"较 UTC 当日开盘涨 {price}% 还是跌 {price}% 时触发"
            if zh
            else f"A {price}% rise or a {price}% drop from the UTC open"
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
        # The web form reads the first lines (frontend/lib/chat/alert-form.ts), so
        # the market the order runs on is named last.
        head = f"{ZH}。" + (f"\n已记下：{'，'.join(kept)}。" if kept else "")
        return (
            f"{head}\n还需确认：\n{ask}\n\n只触发一次。尚未创建任务、调整杠杆或下单。"
            "\n市场：Hyperliquid Testnet 永续。"
        )
    head = f"{EN}." + (f"\nNoted: {', '.join(kept)}." if kept else "")
    return (
        f"{head}\nStill needed:\n{ask}\n\nIt triggers once. No task, leverage "
        "change or order has been made.\nMarket: Hyperliquid Testnet perp."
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
    if found["direction"] != action.direction or action.basis != found.get(
        "basis", "price"
    ):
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
    # A plain dollar order may leave expiry and cadence to the approval card.
    strict = found.get("strict", True)
    if (strict or found["lasts"]) and found["lasts"] != action.lasts:
        wrong.append("expiry")
    if (strict or found["interval"]) and found["interval"] != action.interval:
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
