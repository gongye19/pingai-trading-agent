import re
from decimal import Decimal
from typing import Annotated, Literal, NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

# Any ticker: a Yahoo symbol (NVDA, XBI, ^NDX, BTC-USD) or an exact Hyperliquid coin
# (ETH, xyz:NVDA). Tradability and data availability are checked when used.
Symbol = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9.^=:/_-]{1,24}$"),
]
MAX_CLOSES = 100
# Short crypto names that Yahoo lists with a -USD suffix.
CRYPTO = frozenset({"BTC", "ETH", "HYPE", "AVAX", "SOL"})


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Check(Strict):
    closes: list[float] = Field(min_length=2, max_length=MAX_CLOSES)
    expected: bool


PriceBasis = Literal[
    "Previous close", "5 sessions ago", "20-session high", "Session open"
]


class Plan(Strict):
    name: str = Field(min_length=1, max_length=80, description="Short title")
    symbol: Symbol = Field(
        description="Yahoo ticker such as GOOGL, XBI or ^NDX, or a Hyperliquid coin "
        "such as ETH or xyz:NVDA when source is hyperliquid"
    )
    source: Literal["yahoo", "hyperliquid"] = Field(
        default="yahoo", description="Daily bars from Yahoo Finance or Hyperliquid"
    )
    missing: Literal["fail", "skip"] = Field(
        default="fail",
        description="skip drops empty or inconsistent rows the data tools reported; "
        "say so in the answer",
    )
    mode: Literal["dsl", "python"] = Field(
        description="dsl only for one percentage change against one basis. Moving "
        "averages, streaks and multi-condition rules need python"
    )
    condition: str = Field(
        min_length=1,
        max_length=500,
        description="Entry rule in the user's language. For dsl state the exact %",
    )
    days: int = Field(
        ge=7, le=1095, description="Calendar days to test: ask the user's window"
    )
    hold: int = Field(
        ge=1, le=365, description="Trading sessions held, then sold at the open"
    )
    capital: float = Field(
        ge=1, le=10000000, multiple_of=0.01, description="Initial cash in USD"
    )
    amount: float = Field(
        ge=1, le=10000000, multiple_of=0.01, description="USD per buy"
    )
    basis: PriceBasis = "Previous close"
    direction: Literal["drops", "rises"] = "drops"
    side: Literal["long", "short"] = Field(
        default="long",
        description="long buys on the signal; short sells first and buys back after "
        "the holding sessions",
    )
    pct: float = Field(default=3, gt=0, lt=100)
    crossing: bool = Field(default=False, description="Only the first day it triggers")
    code: str = Field(
        default="",
        max_length=2400,
        description="python only: def signal(closes) returning bool. closes holds up "
        "to 100 daily closes oldest first, including today. Return False on short "
        "history. No imports, attributes, annotations or mutating methods. Use "
        "comprehensions, sorted, len, sum, min, max, abs and range",
    )
    checks: list[Check] = Field(
        default_factory=list,
        max_length=5,
        description="python only: one check expected True and one expected False",
    )

    @model_validator(mode="after")
    def validate_logic(self):
        if self.amount > self.capital:
            raise ValueError("Per buy exceeds initial capital")
        if (
            self.mode == "dsl"
            and not {"pct", "direction", "basis"} <= self.model_fields_set
        ):
            raise ValueError("Specify pct, direction and basis explicitly for DSL")
        if self.mode == "dsl" and (self.code or self.checks):
            raise ValueError("DSL must not include code or checks")
        if self.mode == "python" and (
            not self.code or {c.expected for c in self.checks} != {False, True}
        ):
            raise ValueError("Python needs code and both positive and negative tests")
        return self


class Suggestion(Strict):
    kind: Literal["preference", "thesis", "lesson"]
    body: str = Field(min_length=1, max_length=600)


class Need(NamedTuple):
    required: tuple[str, ...]
    use: str


# One table drives validation and the schema the model reads. Reads are model tools.
ACTIONS = {
    "alert": Need(
        ("symbol", "direction", "threshold"),
        "Tracked condition. For a percent move from the UTC daily open set basis "
        "utc_open and threshold to the positive percent. Never treat a percent as a "
        "dollar level. To trade when it fires, set side and exactly one of usd or "
        "quantity (reduce for exits): the user approves once now and the Testnet "
        "order is placed automatically when it fires, then the task ends. The coin "
        "must be a Hyperliquid perp. Leverage the user gives for that order belongs "
        "on this alert with cross, never a separate leverage action. Set lasts, for "
        "example today for 'if ETH drops 3% today'.",
    ),
    "task": Need(
        ("query", "source"),
        "Recurring news search with a concise keyword. Keep the requested source. "
        "Daily with dailyAt and zone, otherwise every interval seconds.",
    ),
    "order": Need(
        ("symbol", "side", "usd"),
        "Explicit immediate Testnet order. For USDC spot use market=spot "
        "and exact coin (@index or PURR/USDC), omit reduce. For post-only set "
        "postOnly=true and limit. For perps use exact coin from "
        "find_market (main or builder dex, such as xyz:NVDA). Never guess the amount, "
        "side, coin or limit. Omit limit for IOC with a price guard. sell reduces a "
        "long unless reduce is false, which opens a short; buy with reduce true "
        "closes a short.",
    ),
    "close": Need(
        ("symbol",),
        "Close the whole Testnet position in this coin at market with a price guard.",
    ),
    "tpsl": Need(
        ("symbol", "tpsl", "trigger"),
        "Take-profit (tp) or stop-loss (sl) for the whole Testnet position: a "
        "reduce-only market order when the mark crosses trigger.",
    ),
    "modify": Need(
        ("oid",),
        "Change one open Testnet order: new limit and/or usd. Give symbol for "
        "builder-dex orders.",
    ),
    "cancel": Need(
        ("oid",),
        "Cancel one explicit Testnet order id. For spot also give market=spot "
        "and exact coin. Give symbol for builder-dex orders.",
    ),
    "twap": Need(
        ("symbol", "side", "usd", "minutes"),
        "Native Testnet TWAP, 5 to 1440 minutes. No limit. Set randomize if "
        "requested. For USDC spot set market=spot. Perp reduction "
        "rules as for order.",
    ),
    "twap_cancel": Need(
        ("symbol", "twapId"),
        "Cancel an accepted workspace TWAP by exact coin, market and twapId (not oid).",
    ),
    "cancel_all": Need(
        (),
        "Cancel open Testnet perp orders on one dex, or only those in symbol if given.",
    ),
    "leverage": Need(
        ("symbol", "leverage"),
        "Set Testnet leverage for a coin now, only when the user asks for that "
        "change alone; cross false means isolated margin.",
    ),
    "publish": Need(
        ("capital", "usd"),
        "Run the latest completed strategy backtest in this conversation on Testnet: "
        "the user approves once, then each signal places its Testnet order "
        "automatically (simulated and labelled when the symbol is not on Testnet). "
        "Ask for both amounts if absent.",
    ),
    "delete": Need(
        ("target",), "Hide and stop one non-draft alert or task after confirmation."
    ),
    "pause": Need(("target",), "Pause one item listed in context.jobs."),
    "resume": Need(("target",), "Resume one item listed in context.jobs."),
    "run": Need(("target",), "Run one active item listed in context.jobs now."),
}
TRADES = frozenset(
    {
        "order",
        "close",
        "tpsl",
        "modify",
        "cancel",
        "cancel_all",
        "leverage",
        "twap",
        "twap_cancel",
    }
)


_NOTICE = re.compile(
    r"提醒|通知|告诉我|发消息|发个消息|预警|跟踪|监控|"
    r"\b(?:alerts?|notify|ping|tell me|remind|track|watch)\b",
    re.I,
)
_ORDER = re.compile(
    r"买|卖|下单|平掉|交易(?!日|所|时间)|开仓|平仓|加仓|减仓|做多|做空|止盈|止损|"
    r"\b(?:buy|sell|trade|order|long|short|close|reduce|enter|exit)\b",
    re.I,
)
# A negation covers the order verbs it joins: 不要买卖, do not buy or sell.
_ZH_ORDER = r"(?:买|卖|交易|下单|开仓|平仓|加仓|减仓|做多|做空|止盈|止损)"
_EN_ORDER = r"(?:buy|sell|trad(?:e|ing)|orders?)"
_NEGATED_ORDER = re.compile(
    r"(?:不(?:要|用|需要|必|想)?|别|无需|勿)(?:再|自动|帮我|替我|给我|直接|\s)*"
    rf"{_ZH_ORDER}(?:\s*(?:或者|或|、|/)?\s*{_ZH_ORDER})*|"
    r"\b(?:do not|don['’]t|never|no)\s+(?:place an? )?"
    rf"{_EN_ORDER}(?:\s*(?:/|\bor\b|\bnor\b)\s*{_EN_ORDER})*\b",
    re.I,
)


def notification_only(question: str) -> bool:
    """A proposed alert must not inherit order terms from a notification request."""
    return bool(_NOTICE.search(question)) and not _ORDER.search(
        _NEGATED_ORDER.sub("", question)
    )


# A price level reached, held or crossed. Setting a limit or leverage "to" a value is
# not a condition: 限价设到 1900 and 杠杆提高到 5 倍 stay immediate.
_CONDITIONAL = re.compile(
    r"(?<![设调改提降加减])(?:到|至)\s*[$￥]?\s*\d+(?:\.\d+)?(?!\s*(?:倍|[xX×]|\d))|"
    r"(?:上穿|下穿|站上|上破|下破|超过|不低于|不高于|满|[≥≤<>])\s*[$￥]?\s*\d|"
    r"\d\s*(?:美元|美金|刀|USDC?|U)?\s*(?:的?时候?|之时|或?以上|或?以下)|"
    r"如果|假如|假设|若|一旦|等到|触及|触发|突破|跌破|低于|高于|达到|"
    r"(?:涨|跌|升|降|回撤|回调|反弹)\s*(?:到|至|超|幅|了|破|时|后|就|上|下|过|穿|"
    r"[0-9一二两三四五六七八九十])|"
    r"\b(?:if|when|once|whenever|unless|until|above|below|drops?|falls?|rises?|"
    r"hits?|reaches?|crosses?|triggers?)\b",
    re.I,
)


_INSPECT = re.compile(
    r"看下|看一下|查看|查|只看|不操作|有没|是否|吗[？?。！!]*$|"
    r"撤销|撤掉|撤单|取消|交易记录|交易历史|建议|应不应该|该不该|适合|"
    r"\b(?:show|list|check|inspect|status|history|look up|do i have|what|did|is my|"
    r"are my|was my|were my|have i|any open|should|recommend|advice|"
    r"cancel|revoke|withdraw)\b",
    re.I,
)


def conditional_order(question: str) -> bool:
    return bool(
        _CONDITIONAL.search(question)
        and re.search(
            r"买|賣|卖|買|下单|开仓|平仓|做多|做空|开多|开空|杠杆|槓桿|"
            r"\b(?:buy|sell|long|short|leverage|place an? order)\b",
            question,
            re.I,
        )
    )


def direct_order_requested(question: str) -> bool:
    """A direct order or close cannot stand in for a trigger or a notification."""
    return bool(
        _ORDER.search(question)
        and not _INSPECT.search(question)
        and not _NEGATED_ORDER.search(question)
        and not _CONDITIONAL.search(question)
    )


def dangerous(action):
    """Trades, armed orders and Testnet strategies wait for a person in a dialog."""
    return (
        action.kind in TRADES
        or action.kind == "publish"
        or bool(action.kind == "alert" and action.side)
    )


def reduce_only(side: str, reduce: bool | None) -> bool:
    """Sells reduce a long unless the request explicitly opens a short."""
    return side == "sell" if reduce is None else reduce


class Action(Strict):
    kind: Literal[tuple(ACTIONS)] = Field(
        description=" ".join(
            f"{k}: needs {', '.join(n.required) or 'nothing'}. {n.use}"
            for k, n in ACTIONS.items()
        )
    )
    market: Literal["perp", "spot"] = "perp"
    postOnly: StrictBool = False
    minutes: int | None = Field(default=None, ge=5, le=1440, strict=True)
    randomize: StrictBool | None = None
    twapId: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,19}$")
    symbol: (
        Symbol | Annotated[str, StringConstraints(pattern=r"^@[0-9]{1,5}$")] | None
    ) = Field(
        default=None,
        description="Use a plain stock ticker (NVDA) for company price notifications. "
        "Use the exact Hyperliquid coin for orders, crypto or explicitly "
        "requested perpetuals (ETH, xyz:NVDA).",
    )
    direction: Literal["above", "below"] | None = None
    basis: Literal["price", "utc_open"] = "price"
    threshold: float | None = Field(
        default=None, gt=0, le=1e10, description="USD price, or percent for utc_open"
    )
    interval: int = Field(default=300, ge=60, le=604800, description="Seconds")
    dailyAt: str | None = Field(
        default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$", description="HH:MM"
    )
    zone: str = Field(default="Asia/Hong_Kong", max_length=60, description="IANA zone")
    query: str | None = Field(default=None, min_length=1, max_length=150)
    source: Literal["Hacker News", "Yahoo Finance", "X"] | None = Field(
        default=None, description="X requires the user's authorization"
    )
    side: Literal["buy", "sell"] | None = None
    usd: float | None = Field(
        default=None,
        ge=1,
        le=10000000,
        multiple_of=0.01,
        description="Order notional or per-buy amount",
    )
    capital: float | None = Field(
        default=None, ge=1, le=10000000, multiple_of=0.01, description="Initial cash"
    )
    limit: float | None = Field(default=None, gt=0, le=1e9)
    reduce: bool | None = Field(
        default=None, description="Orders only: true closes or reduces a position"
    )
    oid: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,19}$")
    tpsl: Literal["tp", "sl"] | None = None
    trigger: float | None = Field(default=None, gt=0, le=1e9, description="USD")
    quantity: str | None = Field(
        default=None,
        pattern=r"^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?$",
        description="Alert orders only: exact base quantity as a decimal string, "
        "such as 1 for one NVDA. Never derive it from usd, price or leverage",
    )
    leverage: int | None = Field(default=None, ge=1, le=50)
    cross: StrictBool | None = Field(
        default=None,
        description="true cross, false isolated. With leverage on alert orders",
    )
    lasts: Literal["today", "24h", "7d", "30d"] | None = Field(
        default=None, description="Alerts: when the tracked condition expires (UTC)"
    )
    target: UUID | None = Field(default=None, description="Exact id from context.jobs")
    executionMode: Literal["simulation", "testnet"] | None = Field(
        default=None,
        description="Publish only. Choose simulation for local paper trading.",
    )
    strategy: UUID | None = Field(
        default=None, description="Set by the host for strategy orders. Omit."
    )

    @model_validator(mode="after")
    def required_fields(self):
        if self.market == "spot":
            if (
                self.kind not in ("order", "cancel", "twap", "twap_cancel")
                or not self.symbol
                or self.strategy
                or self.reduce is not None
                or self.leverage is not None
            ):
                raise ValueError(
                    "Spot needs a pair and no leverage, strategy or reduce flag"
                )
        elif self.symbol and self.symbol.startswith("@"):
            raise ValueError("Use market=spot for a spot pair")
        if self.postOnly and (
            self.kind != "order" or self.limit is None or self.strategy
        ):
            raise ValueError("Post-only requires an explicit limit order")
        if self.kind != "twap" and (
            self.minutes is not None or self.randomize is not None
        ):
            raise ValueError("Only TWAP accepts duration or randomization")
        if self.twapId is not None and (
            self.kind != "twap_cancel" or int(self.twapId) >= 2**64
        ):
            raise ValueError("Invalid TWAP cancellation id")
        if (
            self.kind in ("twap", "twap_cancel")
            or self.market == "spot"
            or self.postOnly
        ):
            extra = [
                self.leverage,
                self.trigger,
                self.tpsl,
                self.strategy,
                self.direction,
                self.threshold,
                self.lasts,
            ]
            if self.kind != "order":
                extra.append(self.limit)
            if self.kind != "cancel":
                extra.append(self.oid)
            if self.kind in ("cancel", "twap_cancel"):
                extra.extend([self.side, self.usd, self.reduce])
            if any(x is not None for x in extra) or self.cross is False:
                raise ValueError("Incompatible trading instructions")
        if self.executionMode is not None and self.kind != "publish":
            raise ValueError("Only publication accepts an execution mode")
        if any(getattr(self, k) is None for k in ACTIONS[self.kind].required):
            raise ValueError("Ask for missing tool parameters")
        if self.kind == "alert":
            self.alert_terms()
        elif self.quantity is not None:
            raise ValueError("Only alert orders accept an exact quantity")
        if self.kind == "leverage" and self.cross is None:
            self.cross = True
        if self.kind == "modify" and self.limit is None and self.usd is None:
            raise ValueError("Give the new limit or usd")
        if self.basis == "utc_open" and (self.kind != "alert" or self.threshold >= 100):
            raise ValueError("UTC open requires a percentage alert below 100%")
        if self.kind == "task" and self.interval < 300 and not self.dailyAt:
            raise ValueError("News polling needs at least 300 seconds")
        try:
            ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use an IANA time zone") from None
        return self

    def alert_terms(self):
        sized = (self.usd is not None) + (self.quantity is not None)
        if self.side is None:
            if sized or self.leverage is not None or self.cross is not None:
                raise ValueError("A price-only alert has no order terms")
            return
        if sized != 1:
            raise ValueError("An alert order needs exactly one of usd or quantity")
        if self.quantity is not None and float(self.quantity) <= 0:
            raise ValueError("Quantity must be positive")
        if (self.leverage is None) != (self.cross is None):
            raise ValueError("Give leverage together with cross or isolated margin")
        if self.leverage is not None and reduce_only(self.side, self.reduce):
            raise ValueError("A reduce-only alert cannot change leverage")


class Details(Strict):
    """What the user stated for a request that still misses details. Only their own
    values; leave every unstated term empty, never a default or a guess."""

    intent: Literal["conditional_order", "strategy"] = Field(
        description="conditional_order: one order placed once when a price "
        "condition is met. strategy: a repeatable rule or a strategy to build."
    )
    symbol: Symbol | None = Field(
        default=None, description="Exact Hyperliquid Testnet coin, e.g. xyz:NVDA"
    )
    side: Literal["buy", "sell"] | None = None
    threshold: Decimal | None = Field(default=None, gt=0, description="Trigger price")
    direction: Literal["above", "below"] | None = Field(
        default=None, description="Only when the user said rises to or falls to"
    )
    quantity: Decimal | None = Field(default=None, gt=0, description="Base quantity")
    usd: Decimal | None = Field(default=None, gt=0, description="USD notional")
    contracts: Decimal | None = Field(default=None, gt=0, description="Contracts")
    leverage: int | None = Field(default=None, ge=1, le=50)
    cross: StrictBool | None = Field(
        default=None, description="true cross, false isolated"
    )
    lasts: Literal["today", "24h", "7d", "30d"] | None = None
    interval: int | None = Field(default=None, ge=60, le=604800, description="Seconds")
    reduce: StrictBool | None = Field(default=None, description="true reduce only")
    question: str | None = Field(
        default=None,
        max_length=400,
        description="strategy only: one short question for only the missing details, "
        "keeping the stated repetition and size",
    )


class Idea(Strict):
    title: str = Field(min_length=1, max_length=80)
    hypothesis: str = Field(
        min_length=1, max_length=600, description="What to check, in the user's words"
    )
    symbols: list[Symbol] = Field(min_length=1, max_length=6)
    days: int = Field(
        ge=1, le=1095, description="Look-back window the user asked for, in days"
    )
    method: str = Field(
        min_length=1,
        max_length=600,
        description="How to measure it: series, comparison and figures to report",
    )


class Decision(Strict):
    run: UUID
    approve: bool


class Chat(Strict):
    # The server rebuilds history from this account's synced session.
    session_id: str | None = Field(default=None, max_length=100)
    question: str = Field(min_length=1, max_length=3000)
    request_id: UUID | None = None
    prior_questions: list[Annotated[str, Field(min_length=1, max_length=3000)]] = Field(
        default_factory=list, max_length=12
    )

    @model_validator(mode="after")
    def session_required(self):
        if (self.request_id or self.prior_questions) and not self.session_id:
            raise ValueError("Continuing or stopping a question requires a session")
        return self


class StopChat(Strict):
    session_id: str = Field(min_length=1, max_length=100)
    request_id: UUID
