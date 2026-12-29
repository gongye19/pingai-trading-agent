"""Server-written replies about a pending idea check, backtest, price alert or
conditional order.

A confirmation question is generated from the stored draft, so a "yes" can only
approve exactly the version it describes. Suggested terms are marked as such.
"""

from decimal import Decimal

from app.conversation.task_state import hold_sessions, value

NAMES = {
    "symbols": ("标的", "symbol"),
    "window": ("回测区间", "look-back"),
    "side": ("多空方向", "long or short"),
    "entry": ("入场条件", "entry rule"),
    "basis": ("基准价", "price basis"),
    "hold": ("持有方式", "holding period"),
    "capital": ("本金", "capital"),
    "amount": ("每笔金额", "amount per trade"),
    "benchmark": ("对比基准", "benchmark"),
    "hypothesis": ("要验证的假设", "claim to check"),
    "trigger": ("触发价格", "trigger price"),
    "trade": ("买入还是卖出", "buy or sell"),
    "leverage": ("杠杆倍数", "leverage"),
    "margin": ("逐仓还是全仓", "isolated or cross margin"),
    "lasts": ("有效期", "expiry"),
    "cadence": ("检查频率", "check interval"),
    "reduce": ("只减仓还是开仓", "reduce only or open"),
    "search": ("检索内容", "what to search for"),
    "source": (
        "来源（Hacker News、Yahoo Finance 或 X）",
        "source (Hacker News, Yahoo Finance or X)",
    ),
    "daily": ("每天的时间", "time each day"),
    "schedule": ("检索频率或每天的时间", "how often, or the time each day"),
    "direction": ("涨到还是跌到时触发", "on a rise to it or a fall to it"),
    "market": ("永续还是现货", "perp or spot"),
}
# Labels that differ for a price alert or a conditional order.
WATCH_NAMES = {
    "amount": (
        "实际数量或美元金额，二选一",
        "exact quantity or USD amount, one of them",
    ),
}
# Labels that differ for a scheduled search.
NEWS_NAMES = {"cadence": ("检索频率", "how often to search")}
WATCH = frozenset({"alert", "tracking"})
# Tasks that are created rather than started, and end with their card.
CREATED = WATCH | {"news"}
NOUN = {
    "strategy": ("回测", "backtest"),
    "idea": ("验证", "check"),
    "alert": ("提醒", "alert"),
    "tracking": ("条件单", "conditional order"),
    "news": ("定时检索", "scheduled search"),
    "control": ("任务控制", "monitor control"),
}
LASTS = {
    "today": ("今天（UTC）", "today (UTC)"),
    "24h": ("24 小时", "24 hours"),
    "7d": ("7 天", "7 days"),
    "30d": ("30 天", "30 days"),
}
BASIS = {
    "previous_close": ("较前收", "the previous close"),
    "session_open": ("较当日开盘", "the session open"),
    "5_sessions_ago": ("较 5 个交易日前收盘", "the close 5 sessions ago"),
    "20_session_high": ("较 20 日最高收盘", "the 20-session high"),
    "last_buy": ("较上次买入价", "the last buy price"),
}
UNREAD = (
    "未能确认这条消息的意图，未启动任何任务。请把要补充或修改的内容完整再说一次。",
    "I couldn't confirm what this message asks, so nothing started. Please say the "
    "whole request again, with anything you added or changed.",
)
UNCHANGED = (
    "未能确认这条消息是否改动了待定条款，条款保持不变，未启动任何任务。",
    "I couldn't confirm whether this message changes the pending terms, so they "
    "stay as they were and nothing started.",
)
NOT_NOW = ("好的，先不开始。", "OK, not starting yet.")
NOTHING_STARTED = ("未启动任何任务。", "Nothing started.")
READY_LATER = (
    "要开始时告诉我，我会先列出条款请你确认。",
    "When you want to start, say so and I'll list the terms for you to confirm.",
)
NOTHING_OFFERED = (
    "没有待确认的条款，未启动任何任务。",
    "There are no terms awaiting confirmation, so nothing started.",
)
CONTROL_UNREAD = (
    "尚未操作。请写明要暂停、恢复、删除或立即运行哪一条任务，例如标的或任务编号。",
    "Nothing changed. Please say which task to pause, resume, delete or run, for "
    "example by symbol or task ID.",
)
# A message whose control could not be confirmed: the server asks, never assumes
# the user asked for none.
CONTROL_UNSURE = (
    "尚未操作，已有的提醒、条件单和定时搜索保持原样。如要暂停、恢复、删除或立即运行"
    "其中某条，请写明操作和标的或任务编号。",
    "Nothing changed; existing alerts, conditional orders and scheduled searches "
    "stay as they are. To pause, resume, delete or run one now, name the operation "
    "and its symbol or task ID.",
)
NOT_READ = (
    "未能确认这条消息的要求，本条回复没有创建、修改或执行任何任务。请再说一次。",
    "This message could not be confirmed, so nothing was created, changed or run "
    "in this reply. Please say it again.",
)
CONTROL_KEPT = (
    "好的，尚未操作，任务保持原样。",
    "OK. Nothing changed; the tasks stay as they are.",
)
CONTROL_EFFECT = {
    "pause": (
        "暂停后任务不再检查或运行，之后可以恢复。",
        "Once paused, a task stops checking or running until it is resumed.",
    ),
    "resume": (
        "恢复后任务按原来的设置继续运行。",
        "Once resumed, a task runs again with its settings.",
    ),
    "delete": (
        "删除后任务停止并从列表中隐藏，已有的通知和审计记录保留。",
        "Deleting stops a task and hides it; its notifications and audit records stay.",
    ),
    "run": (
        "立即运行会按当前设置执行一次。",
        "Running now checks once with the current settings.",
    ),
}
CONTROL_HOW = (
    "要操作时请写明任务（标的或编号），服务端会为每条生成确认卡片，确认后才执行。"
    "这条消息尚未操作。",
    "To do it, name the tasks (symbol or ID); each gets a card to confirm before "
    "anything runs. Nothing changed in this message.",
)


def control_unchanged(act, op, zh):
    """A message about controls that asks for none now: what stays, and how a
    control would be asked for. Fixed text: nothing was paused, resumed, run or
    deleted in this reply."""
    if act in ("cancel", "defer"):
        return pick(CONTROL_KEPT, zh)
    effect = pick(CONTROL_EFFECT[op], zh) if op in CONTROL_EFFECT else ""
    return (
        effect + pick(CONTROL_HOW, zh)
        if zh
        else " ".join(x for x in (effect, pick(CONTROL_HOW, zh)) if x)
    )


BLOCKED = {
    "news_schedule": (
        "尚未创建。同时给了检索频率和每天的时间，请二选一：按固定频率，还是每天固定时间。",
        "Nothing created. Both an interval and a daily time were given; choose one: "
        "a fixed interval, or a fixed time each day.",
    ),
    "spot_market": (
        "尚未创建。Hyperliquid Testnet 的条件单和币种提醒只按永续合约执行，"
        "不能按现货或现股下单，也不会改成永续。可以改成永续合约，或改为只通知的股价提醒。",
        "Nothing created. Hyperliquid Testnet conditional orders and coin alerts run "
        "on perpetuals only; they cannot use spot or the share itself, and will not "
        "be switched to a perp. Choose the perp, or a notify-only share price alert.",
    ),
    "perp_symbol": (
        "尚未创建。要求的是 Hyperliquid Testnet 永续合约，但标的不是 Testnet 上的"
        "永续代码，也不会改按股票行情。请写明准确的永续代码，例如 xyz:NVDA。",
        "Nothing created. You asked for a Hyperliquid Testnet perpetual, but the "
        "symbol is not a Testnet perp code, and the stock quote will not be used "
        "instead. Please give the exact perp code, for example xyz:NVDA.",
    ),
    "market_lookup": (
        "尚未创建。暂时读不到 Hyperliquid Testnet 的市场列表，无法核对你指定的市场，"
        "请稍后再试。",
        "Nothing created. The Hyperliquid Testnet market list could not be read, so "
        "the market you stated cannot be checked. Please try again later.",
    ),
    "hold_to_end_too_long": (
        "尚未开始。持有到期末需要每笔持有 {days} 个交易日，超过回测上限 365，"
        "不能安全表达，也不会截断成 365 天提前卖出。请把回测区间缩短到 365 天以内，"
        "或改成固定持有天数。",
        "Nothing started. Holding every buy to the end needs {days} sessions, over "
        "the 365-session limit, so it cannot be tested safely and will not be cut to "
        "365. Shorten the look-back to 365 days or less, or choose a fixed hold.",
    ),
    "amount_unit": (
        "尚未开始。回测只支持每笔固定美元金额，无法按{unit}测试，也不会换算成美元金额。",
        "Nothing started. Backtests size each buy in US dollars and cannot test "
        "{unit}; no dollar amount will be substituted.",
    ),
    "basis_unsupported": (
        "尚未开始。回测不支持以上次买入价为基准，也不会改用其他基准。",
        "Nothing started. Backtests cannot measure from the last buy price, and no "
        "other basis will be substituted.",
    ),
    "one_symbol": (
        "尚未开始。策略回测一次只测一个标的，请选择一个。",
        "Nothing started. A strategy backtest tests one symbol; please choose one.",
    ),
    "amount_over_capital": (
        "尚未开始。每笔金额超过了本金，请调整其中一项。",
        "Nothing started. The amount per trade exceeds the capital; adjust one.",
    ),
    "window_too_short": (
        "尚未开始。策略回测区间至少 7 天。",
        "Nothing started. A strategy backtest needs a look-back of at least 7 days.",
    ),
    "watch_one_symbol": (
        "尚未创建。一个提醒或条件单只跟踪一个标的，请选择一个。",
        "Nothing created. An alert or conditional order tracks one symbol; please "
        "choose one.",
    ),
    "other_price": (
        "尚未创建。提醒和条件单只按实时价格触发（Hyperliquid Testnet 中间价或股票行情"
        "报价），不能按收盘价、标记价或指数价触发，也不会改用其他价格。请改用实时价格，"
        "或取消。",
        "Nothing created. Alerts and conditional orders fire on the live price (the "
        "Hyperliquid Testnet mid or the stock quote), not on a close, mark or index "
        "price, and no other price will be substituted. Use the live price, or "
        "cancel.",
    ),
    "reduce_leverage": (
        "尚未创建。只减仓的条件单不能同时调整杠杆。请去掉杠杆，或改为开仓。",
        "Nothing created. A reduce-only conditional order cannot change leverage. "
        "Drop the leverage, or open a position instead.",
    ),
}
UNITS = {"contracts": ("合约张数", "contracts"), "quantity": ("数量", "quantities")}


def pick(pair, zh):
    return pair[0] if zh else pair[1]


def number(text):
    return f"{Decimal(str(text)).normalize():,f}"


def names(terms, zh, kind=None):
    labels = NAMES | (WATCH_NAMES if kind in WATCH else {})
    labels |= NEWS_NAMES if kind == "news" else {}
    return ("、" if zh else ", ").join(pick(labels[n], zh) for n in terms)


def missing(terms, zh):
    if zh:
        return f"尚未开始。还缺：{names(terms, zh)}。"
    return f"Nothing started. Still needed: {names(terms, zh)}."


def rejected(terms, zh):
    if zh:
        return f"未能在原话中核对到：{names(terms, zh)}，这些条款未记录。"
    kept = names(terms, zh)
    return f"These terms did not match your words and were not kept: {kept}."


def cancelled(draft, zh):
    noun = pick(NOUN[draft["kind"]], zh)
    if zh:
        return f"已取消待定的{noun}，未启动任何任务。"
    return f"Cancelled the pending {noun}. Nothing started."


def blocked(draft, reason, zh):
    if draft["kind"] in WATCH and reason == "one_symbol":
        reason = "watch_one_symbol"
    window = value(draft, "window") or {}
    unit = (value(draft, "amount") or {}).get("unit", "contracts")
    return pick(BLOCKED[reason], zh).format(
        days=window.get("days", ""), unit=pick(UNITS.get(unit, UNITS["contracts"]), zh)
    )


def suggested(draft, name, zh):
    entry = draft["terms"].get(name)
    if not entry or entry["source"] == "user":
        return ""
    if entry["source"] == "disputed":
        return (
            "（未核对到你的修改，仍为原值）" if zh else " (your change was not matched)"
        )
    return "（建议）" if zh else " (suggested)"


def entry_text(draft, zh):
    entry, basis = value(draft, "entry"), value(draft, "basis")
    side = value(draft, "side")["side"]
    act = pick(("买入", "buy") if side == "long" else ("卖出做空", "sell short"), zh)
    if entry.get("pct") is None:
        return (f"入场：{entry['rule']}" if zh else f"enter on: {entry['rule']}") + (
            suggested(draft, "entry", zh)
        )
    pct = number(entry["pct"])
    falls = entry.get("direction", "drops") == "drops"
    if basis["kind"] == "sma":
        today = basis.get("include_today")
        n = basis["sessions"]
        if today is None:  # Still to be asked; never shown as a default.
            reference = f"较 {n} 日均价" if zh else f"the {n}-session mean"
        else:
            reference = (
                f"较 {n} 日均价（{'含' if today else '不含'}当日收盘）"
                if zh
                else f"the {n}-session mean "
                f"({'including' if today else 'excluding'} today's close)"
            )
    else:
        reference = pick(BASIS[basis["kind"]], zh)
    mark = suggested(draft, "basis", zh)
    if zh:
        return f"{reference}{mark}{'跌' if falls else '涨'} {pct}% 时{act}"
    move = "drop" if falls else "rise"
    return f"{act} on a {pct}% {move} from {reference}{mark}"


def hold_text(draft, zh):
    hold = value(draft, "hold")
    sessions = hold_sessions(draft)
    short = value(draft, "side")["side"] == "short"
    if hold.get("to_end"):
        if zh:
            return f"每笔一直持有到回测结束（按 {sessions} 个交易日上限计，期间不卖出）"
        return (
            f"keep every position to the end of the test (modelled as {sessions} "
            "sessions, never closed early)"
        )
    if zh:
        return f"每笔持有 {sessions} 个交易日后在开盘{'买回' if short else '卖出'}"
    return f"hold each for {sessions} sessions, then {'buy back' if short else 'sell'}"


def trigger_text(trigger, zh):
    price = number(trigger["price"])
    way = trigger.get("direction")
    if trigger.get("basis") == "utc_open":
        move = {"above": ("涨", "rise"), "below": ("跌", "drop")}.get(way)
        if zh:
            return f"较 UTC 当日开盘{move[0] if move else '变动'} {price}% 时触发"
        return f"fires on a {price}% {move[1] if move else 'move'} from the UTC open"
    if way == "above":
        return (
            f"涨到或高于 {price} 美元时触发" if zh else f"fires at or above {price} USD"
        )
    if way == "below":
        return (
            f"跌到或低于 {price} 美元时触发" if zh else f"fires at or below {price} USD"
        )
    return f"触发价 {price} 美元" if zh else f"trigger level {price} USD"


PERP = ("市场：Hyperliquid Testnet 永续", "market: Hyperliquid Testnet perp")


def perp_by_default(draft):
    """An order, or an alert on a Hyperliquid market, with no market type stated
    runs on the Testnet perp, and the recap says so for the user to check."""
    if draft["kind"] == "tracking":
        return True
    symbols = value(draft, "symbols") or ()
    return bool(symbols) and all(
        ":" in s["ticker"] or s.get("listed", True) is True for s in symbols
    )


def watch_terms(draft, zh):
    """A price alert's or conditional order's terms, as stored."""
    parts = []

    def add(name, text):
        parts.append(text + suggested(draft, name, zh))

    if symbols := value(draft, "symbols"):
        tickers = ", ".join(s["ticker"] for s in symbols)
        add("symbols", f"标的 {tickers}" if zh else tickers)
    if market := value(draft, "market"):
        spot = market["kind"] == "spot"
        add("market", pick(("市场：现货", "market: spot") if spot else PERP, zh))
    elif perp_by_default(draft):
        parts.append(pick(PERP, zh))
    if trigger := value(draft, "trigger"):
        add("trigger", trigger_text(trigger, zh))
    if trade := value(draft, "trade"):
        add(
            "trade",
            pick(("买入", "buy") if trade["side"] == "buy" else ("卖出", "sell"), zh),
        )
    if amount := value(draft, "amount"):
        size = number(amount["value"])
        add(
            "amount",
            {
                "usd": f"{size} 美元" if zh else f"{size} USD",
                "quantity": f"实际数量 {size}" if zh else f"quantity {size}",
                "contracts": f"{size} 张" if zh else f"{size} contract(s)",
            }[amount["unit"]],
        )
    if leverage := value(draft, "leverage"):
        add(
            "leverage", f"{leverage['times']} 倍杠杆" if zh else f"{leverage['times']}x"
        )
    if margin := value(draft, "margin"):
        cross = margin["mode"] == "cross"
        add("margin", pick(("全仓", "cross") if cross else ("逐仓", "isolated"), zh))
    if (reduce := value(draft, "reduce")) is not None:
        only = reduce["only"]
        add(
            "reduce", pick(("只减仓", "reduce only") if only else ("开仓", "opens"), zh)
        )
    if lasts := value(draft, "lasts"):
        period = pick(LASTS[lasts["period"]], zh)
        add("lasts", f"有效期 {period}" if zh else f"valid for {period}")
    if cadence := value(draft, "cadence"):
        add(
            "cadence",
            f"每 {cadence['seconds']} 秒检查一次"
            if zh
            else f"checks every {cadence['seconds']}s",
        )
    return ("；" if zh else "; ").join(parts)


def every(seconds, zh):
    for size, zh_unit, en_unit in ((3600, "小时", "h"), (60, "分钟", "min")):
        if seconds % size == 0:
            n = seconds // size
            return f"每 {n} {zh_unit}" if zh else f"every {n}{en_unit}"
    return f"每 {seconds} 秒" if zh else f"every {seconds}s"


def news_terms(draft, zh):
    """A scheduled search's terms, as stored."""
    parts = []
    if search := value(draft, "search"):
        parts.append(f"检索 {search['query']}" if zh else f"search {search['query']}")
    if source := value(draft, "source"):
        parts.append(f"来源 {source['name']}" if zh else f"on {source['name']}")
    if cadence := value(draft, "cadence"):
        parts.append(every(cadence["seconds"], zh))
    if daily := value(draft, "daily"):
        zone = daily.get("zone")
        where = zone or ("香港时间" if zh else "HKT")
        parts.append(
            f"每天 {daily['at']}（{where}）"
            if zh
            else f"daily at {daily['at']} {where}"
        )
    return ("；" if zh else "; ").join(parts)


def created_terms(draft, zh):
    return news_terms(draft, zh) if draft["kind"] == "news" else watch_terms(draft, zh)


def recap(draft, zh):
    """The one confirmation question for this exact draft version."""
    if draft["kind"] in CREATED:
        noun, terms = pick(NOUN[draft["kind"]], zh), created_terms(draft, zh)
        if draft["kind"] == "tracking":
            after = (
                "回复「确认」后生成审批卡片，批准前不会下单"
                if zh
                else "Reply confirm for an approval card; nothing is ordered before "
                "you approve it"
            )
        else:
            after = "回复「确认」后创建" if zh else "Reply confirm to create it"
        if zh:
            return f"请确认{noun}条款：{terms}。{after}，或直接说要改的条款。"
        return (
            f"Please confirm the {noun}: {terms}. {after}, or tell me what to change."
        )
    symbols = ", ".join(s["ticker"] for s in value(draft, "symbols"))
    days = value(draft, "window")["days"]
    window = (f"过去 {days} 天" if zh else f"the past {days} days") + suggested(
        draft, "window", zh
    )
    if draft["kind"] == "idea":
        claim = value(draft, "hypothesis")["text"]
        benchmark = (value(draft, "benchmark") or {}).get("ticker")
        versus = (f"，对比 {benchmark}" if zh else f", against {benchmark}") * bool(
            benchmark
        )
        if zh:
            return (
                f"请确认验证条款：{claim}；标的 {symbols}{versus}；{window}。"
                "回复「确认」后开始，或直接说要改的条款。"
            )
        return (
            f"Please confirm the check: {claim}; {symbols}{versus}; {window}. Reply "
            "confirm to start, or tell me what to change."
        )
    side = value(draft, "side")["side"]
    amount = number(value(draft, "amount")["value"]) + suggested(draft, "amount", zh)
    capital = number(value(draft, "capital")["usd"]) + suggested(draft, "capital", zh)
    entry = entry_text(draft, zh)
    hold = hold_text(draft, zh) + suggested(draft, "hold", zh)
    if zh:
        direction = "做多" if side == "long" else "做空"
        return (
            f"请确认回测条款：{symbols}，回测{window}；{direction}，{entry}；"
            f"每笔 {amount} 美元，本金 {capital} 美元；{hold}。"
            "回复「确认」后开始，或直接说要改的条款。"
        )
    return (
        f"Please confirm the backtest: {symbols}, {window}; {side}, {entry}; "
        f"${amount} per trade, ${capital} capital; {hold}. Reply confirm to start, "
        "or tell me what to change."
    )


def recorded(draft, zh):
    """The terms the server holds, as stored, whether or not they are complete."""
    if draft["kind"] in CREATED:
        return created_terms(draft, zh)
    terms, parts = draft["terms"], []
    side = (value(draft, "side") or {}).get("side")
    if "symbols" in terms:
        tickers = ", ".join(s["ticker"] for s in value(draft, "symbols"))
        parts.append(
            (f"标的 {tickers}" if zh else tickers) + suggested(draft, "symbols", zh)
        )
    if "window" in terms:
        days = value(draft, "window")["days"]
        parts.append(
            (f"回测过去 {days} 天" if zh else f"the past {days} days")
            + suggested(draft, "window", zh)
        )
    if side:
        parts.append(
            pick(("做多", "long") if side == "long" else ("做空", "short"), zh)
        )
    entry = value(draft, "entry")
    if entry and side and (entry.get("pct") is None or "basis" in terms):
        parts.append(entry_text(draft, zh))
    elif entry:
        parts.append(
            (f"入场：{entry['rule']}" if zh else f"enter on: {entry['rule']}")
            + suggested(draft, "entry", zh)
        )
    if amount := value(draft, "amount"):
        size = number(amount["value"])
        if amount["unit"] == "usd":
            size = f"每笔 {size} 美元" if zh else f"${size} per trade"
        else:
            size = f"每笔 {size} {pick(UNITS[amount['unit']], zh)}"
        parts.append(size + suggested(draft, "amount", zh))
    if capital := value(draft, "capital"):
        usd = number(capital["usd"])
        parts.append(
            (f"本金 {usd} 美元" if zh else f"${usd} capital")
            + suggested(draft, "capital", zh)
        )
    if "hold" in terms and side and ("window" in terms or not hold_to_end(draft)):
        parts.append(hold_text(draft, zh) + suggested(draft, "hold", zh))
    elif "hold" in terms:
        # Without a period the hold has no session count yet.
        parts.append(
            pick(("每笔一直持有到回测结束", "keep every position to the end"), zh)
            if hold_to_end(draft)
            else pick(("每笔持有 {} 个交易日", "hold each for {} sessions"), zh).format(
                value(draft, "hold")["sessions"]
            )
        )
        parts[-1] += suggested(draft, "hold", zh)
    if hypothesis := value(draft, "hypothesis"):
        parts.append(hypothesis["text"])
    if benchmark := (value(draft, "benchmark") or {}).get("ticker"):
        parts.append(f"对比 {benchmark}" if zh else f"against {benchmark}")
    return ("；" if zh else "; ").join(parts)


def needed(draft, gaps, zh):
    if draft["kind"] in CREATED:
        return names(dict.fromkeys(gaps), zh, draft["kind"])
    basis = value(draft, "basis") or {}
    if basis.get("kind") == "sma" and basis.get("include_today") is None:
        label = pick(
            ("均价是否含当日收盘", "whether the mean includes today's close"), zh
        )
        rest = names([g for g in gaps if g != "basis"], zh)
        return ("、" if zh else ", ").join(x for x in (rest, label) if x)
    return names(gaps, zh)


def progress(draft, gaps, zh, deferred=False):
    """What the server holds and what it still needs; nothing has started."""
    kept = recorded(draft, zh)
    later = pick(READY_LATER, zh) if deferred and not gaps else ""
    watch = draft["kind"] in CREATED
    if zh:
        text = (
            "好的，先不开始。" if deferred else "尚未创建。" if watch else "尚未开始。"
        )
        text += f"已记录：{kept}。" if kept else ""
        return text + (f"还缺：{needed(draft, gaps, zh)}。" if gaps else "") + later
    text = (
        "OK, not starting yet. "
        if deferred
        else "Nothing created. "
        if watch
        else "Nothing started. "
    )
    text += f"Recorded: {kept}. " if kept else ""
    text += f"Still needed: {needed(draft, gaps, zh)}. " if gaps else ""
    return (text + later).strip()


RESEARCH_ONLY = (
    "本环境仅供研究，不提供下单和带单跟踪。可以改为到价提醒，只通知，不交易。",
    "This site is research only, without orders or order tracking. I can set a "
    "price alert that only notifies you instead.",
)
ACCESS = {
    "address": (
        "请先在「连接」中绑定 Testnet 公共地址。",
        "Connect your public Testnet account address in Connections.",
    ),
    "signing": (
        "请先在「连接」中启用 Testnet API 钱包。",
        "Enable a Testnet API Wallet for this account in Connections.",
    ),
}


def failed(draft, failure, zh):
    """A start the server tried and could not complete, in the server's words."""
    reason = ACCESS.get(failure.get("access")) or (
        f"服务端检查未通过：{failure['detail']}",
        f"The server check failed: {failure['detail']}",
    )
    return progress(draft, [], zh) + ("" if zh else " ") + pick(reason, zh)


def hold_to_end(draft):
    return bool((value(draft, "hold") or {}).get("to_end"))
