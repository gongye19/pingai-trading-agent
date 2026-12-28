"""Small, typed progress facts. Never serialize free text or complete tool payloads."""

import re

# A market id, not a query, display name, venue account or asset address.
TICKER = re.compile(
    r"(?:@[0-9]{1,6}|(?:[a-z][a-z0-9]{0,5}:)?\^?k?[A-Z0-9][A-Z0-9.=_-]{0,11}"
    r"(?:/[A-Z0-9]{1,8})?)"
)
INTERVALS = ("1m", "5m", "15m", "1h", "4h", "1d", "1w")
# Where a price read came from, and why Alpha Vantage was not used (alpha_prices).
VENUES = ("alpha-vantage", "yahoo", "hyperliquid-testnet")
REASONS = (
    "no_access",
    "limit",
    "unavailable",
    "out_of_date",
    "incomplete",
    "split",
    "unsupported_symbol",
    "no_data",
)
PRICE_TYPES = ("close", "delayed", "latest", "mid")
STATES = (
    "review",
    "active",
    "paused",
    "filled",
    "partial",
    "open",
    "resting",
    "unknown",
    "rejected",
    "cancelled",
    "cancel_incomplete",
    "triggered",
    "applied",
    "twap_active",
    "running_in_background",
    "already_running",
    "backtest_running_in_experiments",
    "canceled",
    "unknownOid",
)


def ticker(value):
    return (
        isinstance(value, str)
        and TICKER.fullmatch(value)
        and not value.lower().startswith("0x")
        and not value.isdigit()
    )


def number(value):
    if type(value) not in (int, float, str):
        return None
    text = str(value)
    if re.fullmatch(r"(?:0|[1-9][0-9]{0,10})(?:\.[0-9]{1,12})?", text):
        return text
    return None


def obj(value):
    return value if isinstance(value, dict) else {}


def facts(**values):
    safe = {key: value for key, value in values.items() if value is not None}
    return {"detail": safe} if safe else {}


def bounded(value, maximum, minimum=0):
    return value if type(value) is int and minimum <= value <= maximum else None


def requested(name, args):
    if name == "prepare_action":
        action = obj(args.get("action"))
        if action.get("kind") == "task" and not action.get("dailyAt"):
            return facts(
                intervalSeconds=bounded(action.get("interval", 300), 604800, 60)
            )
        if action.get("kind") in ("order", "twap", "modify", "alert", "publish"):
            side = action.get("side")
            if action.get("kind") == "alert":
                direction = action.get("direction")
                basis = action.get("basis", "price")
                order = side in ("buy", "sell")
                cross = action.get("cross")
                return facts(
                    direction=direction if direction in ("above", "below") else None,
                    threshold=number(action.get("threshold")),
                    basis=basis if basis in ("price", "utc_open") else None,
                    side=side if order else None,
                    usd=number(action.get("usd")) if order else None,
                    quantity=number(action.get("quantity")) if order else None,
                    leverage=bounded(action.get("leverage"), 50, 1) if order else None,
                    cross=cross if order and type(cross) is bool else None,
                )
            return facts(
                side=side if side in ("buy", "sell") else None,
                usd=number(action.get("usd")),
                price=number(action.get("limit")),
                minutes=bounded(action.get("minutes"), 1440, 5)
                if action.get("kind") == "twap"
                else None,
            )
        return {}
    if name == "validate_idea":
        args = obj(args.get("idea"))
    elif name == "propose_strategy":
        args = obj(args.get("plan"))
    key = {
        "price_history": "days",
        "propose_strategy": "days",
        "validate_idea": "days",
        "candles": "bars",
        "funding_history": "hours",
        "order_book": "depth",
        "testnet_history": "days",
        "crypto_sentiment": "days",
    }.get(name)
    if not key:
        return {}
    defaults = {
        "testnet_history": 7,
        "candles": 30,
        "order_book": 10,
        "funding_history": 72,
        "crypto_sentiment": 30,
    }
    value = args.get(key, defaults.get(name))
    data = {key: value} if type(value) is int and 0 < value <= 1095 else {}
    if name == "candles" and args.get("interval", "1d") in INTERVALS:
        data["interval"] = args.get("interval", "1d")
    return facts(**data)


def completed(action, content):
    data = obj(content)
    origin = dict(
        venue=data.get("venue") if data.get("venue") in VENUES else None,
        fallbackReason=data.get("fallbackReason")
        if data.get("fallbackReason") in REASONS
        else None,
    )
    if action in ("find_hyperliquid_market", "search_tickers"):
        rows = data.get("matches")
        if isinstance(rows, list):
            field = "coin" if action == "find_hyperliquid_market" else "symbol"
            names = [obj(row).get(field) for row in rows[:8]]
            matches = list(dict.fromkeys(x for x in names if ticker(x)))
            # A search that found nothing is done with count 0, not a failure.
            return facts(
                matches=matches[:3] or None,
                count=len(matches),
                **({} if action == "find_hyperliquid_market" else origin),
            )
    if action == "read_testnet_account":

        def total(key, rows):
            values = data.get(rows)
            if isinstance(values, list):
                return bounded(data.get(key, len(values)), 1_000_000)

        return facts(
            positions=total("positionCount", "positions"),
            orders=total("orderCount", "orders"),
        )
    if action == "check_order":
        result = obj(data.get("data"))
        state = obj(result.get("order")).get("status", result.get("status"))
        return facts(state=state if state in STATES else None)
    if action == "read_experiment":
        if isinstance(data.get("items"), list):
            return facts(count=len(data["items"]))
        return facts(days=bounded(obj(data.get("plan")).get("days"), 1095, 1))
    lists = {
        "read_news": "results",
        "search_news": "results",
        "search_web": "results",
        "read_x_posts": "results",
        "read_sentiment": "values",
        "read_testnet_history": "data",
        "read_workspace": "items",
    }
    if action in lists:
        rows = data.get(lists[action])
        return facts(count=len(rows) if isinstance(rows, list) else None)
    if action in (
        "start_task",
        "start_alert",
        "start_order_alert",
        "start_publish",
        "start_backtest",
        "start_idea_check",
        "control_task",
    ):
        state = data.get("status")
        return facts(state=state if state in STATES else None)
    if action == "check_price":
        kind = data.get("priceType")
        return facts(
            price=number(data.get("price")),
            priceType=kind if kind in PRICE_TYPES else None,
            **origin,
        )
    if action == "read_market":
        return facts(
            price=number(data.get("markPx")),
            bid=number(data.get("bid")),
            ask=number(data.get("ask")),
        )
    if action in ("read_candles", "read_price_history"):
        candles = action == "read_candles"
        rows = data.get("candles" if candles else "closes")
        if isinstance(rows, list):
            last = rows[-1] if rows else None
            return facts(
                count=len(rows),
                price=number(obj(last).get("close") if candles else last),
                **({} if candles else origin),
            )
    if action == "read_order_book":

        def top(side):
            rows = data.get(side)
            if isinstance(rows, list) and rows:
                return number(obj(rows[0]).get("px"))

        return facts(bid=top("bids"), ask=top("asks"))
    if action == "read_funding":
        count = data.get("samples")
        if type(count) is int and 0 <= count <= 1000:
            return facts(count=count)
    if action in ("prepare_trade", "send_trade"):
        state = data.get("status")
        if state in STATES:
            receipt = obj(data.get("result"))
            if state in ("filled", "partial"):
                return facts(
                    state=state,
                    quantity=number(receipt.get("totalSz")),
                    price=number(receipt.get("avgPx")),
                )
            if state == "review":
                spec = obj(data.get("spec"))
                return facts(
                    state=state,
                    quantity=number(spec.get("quantity")),
                    price=number(spec.get("price")),
                )
            return facts(state=state)
    return {}
